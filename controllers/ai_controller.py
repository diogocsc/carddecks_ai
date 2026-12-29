import json
import logging
import threading

from odoo import api, http
from odoo.http import request

_logger = logging.getLogger(__name__)

CREDITS_PER_DECK = {12: 10, 24: 20, 36: 28, 48: 35}
CREDIT_PACKS = {'500': (500, 499), '1500': (1500, 1199)}  # credits, cents EUR


def public_base_url(scheme, host, forwarded_proto=''):
    """Base URL Stripe should send the buyer back to.

    Behind nginx Odoo sees the request as plain http (TLS is terminated
    at the proxy and X-Forwarded-Proto is not trusted/applied), so
    ``request.httprequest.host_url`` yields ``http://staging...``.
    Stripe then returns the buyer to an http URL that the public
    (https-only) vhost does not serve -- browser "page not found" --
    and the session cookie does not follow. Force https for any
    non-local host; keep the request scheme for local development.
    """
    host = (host or '').strip()
    hostname = host.split(':')[0].lower()
    if hostname in ('localhost', '127.0.0.1', '::1'):
        proto = (forwarded_proto or scheme or 'http').split(',')[0].strip()
        if proto not in ('http', 'https'):
            proto = 'http'
    else:
        proto = 'https'
    return '%s://%s' % (proto, host)


class AiController(http.Controller):

    @http.route('/ai/generate', type='http', auth='user', website=True)
    def generate_page(self, **kwargs):
        account = request.env['carddecks.ai.credit.account'].get_or_create(request.env.user)
        cf = {}
        if request.env.user.has_group('base.group_system'):
            cf = request.env['carddecks.ai.provider'].cloudflare_neurons_today()
        return request.render('carddecks_ai.generate_page', {
            'balance': account.balance,
            'error': kwargs.get('error', ''),
            'cf': cf,
        })

    @http.route('/ai/generate/deck', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def generate_deck(self, theme='', tone='mixed', count='24', lang='pt', with_images=None, **kwargs):
        env = request.env
        count = int(count) if str(count).isdigit() else 24
        credits = CREDITS_PER_DECK.get(count, 20)
        account = env['carddecks.ai.credit.account'].get_or_create(env.user)
        generation = env['carddecks.ai.generation'].sudo().create({
            'user_id': env.user.id, 'kind': 'deck', 'credits': credits,
            'prompt': theme, 'state': 'running',
        })
        try:
            account.debit(credits, 'Generate deck: %s' % theme[:80])
            prompt = (
                'Create a conversation card deck about "%s". Tone: %s. '
                'Exactly %d cards. Language: %s. '
                'Reply ONLY with JSON: {"name": "...", "description": "...", '
                '"cards": ["...", "..."]}. Each card is one question or prompt, '
                'warm and open-ended, no numbering.'
                % (theme, tone, count, 'Portuguese (pt-PT)' if lang == 'pt' else 'English'))
            text = env['carddecks.ai.provider'].generate_text(prompt)
            data = json.loads(text[text.index('{'):text.rindex('}') + 1])
            deck = env['carddecks.deck'].sudo().create({
                'name': data.get('name') or theme,
                'description': data.get('description') or '',
                'creator_user_id': env.user.id,
                'is_public': False,
                'ai_generated': True,
            })
            Card = env['carddecks.card'].sudo()
            for card_text in data.get('cards', [])[:count]:
                Card.create({'deck': deck.id, 'cardText': card_text,
                             'ai_generated': True})
            generation.write({'state': 'done', 'deck_id': deck.id,
                              'provider': env['carddecks.ai.provider'].text_provider()})
            if with_images:
                self._generate_all_images(deck)
            return request.redirect('/my/deck/%d/edit' % deck.id)
        except Exception as e:
            _logger.exception('AI deck generation failed')
            if generation.state == 'running':
                try:
                    account.credit(credits, 'Refund failed generation')
                except Exception:
                    pass
            generation.write({'state': 'failed', 'error': str(e)})
            return request.redirect('/ai/generate?error=' + str(e)[:200])


    @http.route('/ai/generate/cards/<int:deck_id>', type='http', auth='user',
                website=True, methods=['POST'], csrf=True)
    def generate_more_cards(self, deck_id, count='12', tone='mixed', lang='pt', **kwargs):
        env = request.env
        deck = env['carddecks.deck'].sudo().browse(deck_id)
        if not deck.exists() or deck.creator_user_id.id != env.user.id:
            return request.redirect('/my/decks')
        count = int(count) if str(count).isdigit() else 12
        credits = CREDITS_PER_DECK.get(count, 10)
        account = env['carddecks.ai.credit.account'].get_or_create(env.user)
        generation = env['carddecks.ai.generation'].sudo().create({
            'user_id': env.user.id, 'kind': 'cards', 'credits': credits,
            'prompt': deck.name, 'state': 'running', 'deck_id': deck.id,
        })
        try:
            account.debit(credits, 'More cards: %s' % deck.name[:80])
            existing = env['carddecks.card'].sudo().search(
                [('deck', '=', deck.id)], limit=20).mapped('cardText')
            prompt = (
                'Add %d NEW conversation cards to the deck "%s" (%s). Tone: %s. '
                'Language: %s. Do not repeat these existing cards: %s. '
                'Reply ONLY with JSON: {"cards": ["...", "..."]}. '
                'Each card is one question or prompt, warm and open-ended, no numbering.'
                % (count, deck.name, deck.description or '', tone,
                   'Portuguese (pt-PT)' if lang == 'pt' else 'English',
                   ' | '.join(existing)))
            text = env['carddecks.ai.provider'].generate_text(prompt)
            data = json.loads(text[text.index('{'):text.rindex('}') + 1])
            Card = env['carddecks.card'].sudo()
            for card_text in data.get('cards', [])[:count]:
                Card.create({'deck': deck.id, 'cardText': card_text,
                             'ai_generated': True})
            generation.write({'state': 'done',
                              'provider': env['carddecks.ai.provider'].text_provider()})
        except Exception as e:
            _logger.exception('AI more-cards generation failed')
            try:
                account.credit(credits, 'Refund failed generation')
            except Exception:
                pass
            generation.write({'state': 'failed', 'error': str(e)})
        return request.redirect('/my/deck/%d/edit' % deck.id)


    def _generate_image_for(self, deck, kind, credits, prompt, apply,
                            card=None):
        env = getattr(self, '_env', None) or request.env
        account = env['carddecks.ai.credit.account'].get_or_create(env.user)
        generation = env['carddecks.ai.generation'].sudo().create({
            'user_id': env.user.id, 'kind': kind, 'credits': credits,
            'prompt': prompt[:500], 'state': 'running', 'deck_id': deck.id,
            'card_id': card.id if card else False})
        self._last_error = ''
        debited = False
        applied = False
        try:
            account.debit(credits, '%s: %s' % (kind, deck.name[:80]))
            debited = True
            image_b64 = env['carddecks.ai.provider'].generate_image(prompt)
            apply(image_b64)
            applied = True
            generation.write({'state': 'done',
                              'provider': env['carddecks.ai.provider'].image_provider()})
            if getattr(self, '_env', None):
                env.cr.commit()
        except Exception as e:
            _logger.exception('AI image generation failed')
            if applied:
                # Image was generated and saved: keep the debit, no refund,
                # and do not show the user a failure banner.
                generation.write({'state': 'done',
                                  'error': 'post-apply: %s' % e})
                if getattr(self, '_env', None):
                    env.cr.commit()
                return
            if debited:
                try:
                    account.credit(credits, 'Refund failed generation')
                except Exception:
                    pass
            generation.write({'state': 'failed', 'error': str(e)})
            self._last_error = str(e)

    @http.route('/ai/generate/cover/<int:deck_id>', type='http', auth='user',
                website=True, methods=['POST'], csrf=True)
    def generate_cover(self, deck_id, **kwargs):
        env = request.env
        deck = env['carddecks.deck'].sudo().browse(deck_id)
        if not deck.exists() or deck.creator_user_id.id != env.user.id:
            return request.redirect('/my/decks')
        prompt = ('Warm flat editorial illustration, square deck cover, absolutely no text, no letters, no words, no typography, no signage, '
                  'cream background, red turquoise periwinkle gold palette, '
                  'people in conversation. Theme: %s. %s'
                  % (deck.name, deck.description or ''))
        def apply(img):
            url = env['carddecks.ai.provider'].upload_image_to_github(
                'decks/%d/cover-%d.png' % (deck.id, int(__import__('time').time())), img)
            vals = {'image': img, 'ai_cover_generated': True}
            if url:
                vals['url'] = url
            deck.write(vals)
        self._generate_image_for(deck, 'cover', 15, prompt, apply)
        return self._edit_redirect(deck)

    @http.route('/ai/generate/card-image/<int:deck_id>/<int:card_id>',
                type='http', auth='user', website=True, methods=['POST'],
                csrf=True)
    def generate_card_image(self, deck_id, card_id, **kwargs):
        env = request.env
        deck = env['carddecks.deck'].sudo().browse(deck_id)
        card = env['carddecks.card'].sudo().browse(card_id)
        if (not deck.exists() or not card.exists()
                or deck.creator_user_id.id != env.user.id
                or card.deck.id != deck.id):
            return request.redirect('/my/decks')
        prompt = ('Warm flat editorial illustration, square, absolutely no text, no letters, no words, no typography, no signage, cream '
                  'background, red turquoise periwinkle gold palette, '
                  'illustrating this conversation card: %s' % card.cardText)
        def apply(img):
            url = env['carddecks.ai.provider'].upload_image_to_github(
                'decks/%d/card-%d-%d.png' % (deck.id, card.id, int(__import__('time').time())), img)
            vals = {'image': img, 'image_has_text_below': True,
                        'ai_image_generated': True}
            if url:
                vals['url'] = url
            card.write(vals)
        self._generate_image_for(deck, 'card_image', 10, prompt, apply,
                                     card=card)
        return self._edit_redirect(deck)


    def _card_image_prompt(self, card):
        return ('Warm flat editorial illustration, square, absolutely no text, '
                'no letters, no words, no typography, no signage, cream '
                'background, red turquoise periwinkle gold palette, '
                'illustrating this conversation card: %s' % card.cardText)

    def _generate_all_images(self, deck):
        env = getattr(self, '_env', None) or request.env
        cards = env['carddecks.card'].sudo().search([('deck', '=', deck.id)])
        cover_prompt = (
            'Warm flat editorial illustration, square deck cover, absolutely '
            'no text, no letters, no words, no typography, no signage, cream '
            'background, red turquoise periwinkle gold palette, people in '
            'conversation. Theme: %s. %s' % (deck.name, deck.description or ''))
        def apply_cover(img):
            url = env['carddecks.ai.provider'].upload_image_to_github(
                'decks/%d/cover-%d.png' % (deck.id, int(__import__('time').time())), img)
            vals = {'image': img, 'ai_cover_generated': True}
            if url:
                vals['url'] = url
            deck.write(vals)
        self._generate_image_for(deck, 'cover', 15, cover_prompt, apply_cover)
        for card in cards:
            def apply(img, card=card):
                url = env['carddecks.ai.provider'].upload_image_to_github(
                    'decks/%d/card-%d-%d.png' % (deck.id, card.id, int(__import__('time').time())), img)
                vals = {'image': img, 'image_has_text_below': True,
                        'ai_image_generated': True}
                if url:
                    vals['url'] = url
                card.write(vals)
            self._generate_image_for(
                deck, 'card_image', 10, self._card_image_prompt(card), apply,
                card=card)

    @http.route('/ai/generate/all-images/<int:deck_id>', type='http',
                auth='user', website=True, methods=['POST'], csrf=True)
    def generate_all_images(self, deck_id, **kwargs):
        env = request.env
        deck = env['carddecks.deck'].sudo().browse(deck_id)
        if not deck.exists() or deck.creator_user_id.id != env.user.id:
            return request.redirect('/my/decks')
        self._run_background(deck.id, request.env.user.id,
                             lambda ctrl, d: ctrl._generate_all_images(d))
        from urllib.parse import quote
        return request.redirect('/my/deck/%d/edit?ai_error=%s' % (
            deck.id, quote('A gerar imagens em segundo plano. '
                           'Atualiza a página daqui a uns minutos.')))


    def _edit_redirect(self, deck):
        error = getattr(self, '_last_error', '')
        if error:
            from urllib.parse import quote
            return request.redirect(
                '/my/deck/%d/edit?ai_error=%s' % (deck.id, quote(error[:300])))
        return request.redirect('/my/deck/%d/edit' % deck.id)


    @http.route('/ai/credits', type='http', auth='user', website=True)
    def credits_page(self, **kwargs):
        account = request.env['carddecks.ai.credit.account'].get_or_create(
            request.env.user)
        return request.render('carddecks_ai.credits_page',
                              {'balance': account.balance, 'message': ''})


    @http.route('/ai/credits/buy/<string:pack>', type='http', auth='user',
                website=True, methods=['POST'], csrf=True)
    def buy_credits(self, pack, **kwargs):
        import stripe
        if pack not in CREDIT_PACKS:
            return request.redirect('/ai/credits')
        credits, cents = CREDIT_PACKS[pack]
        config = request.env['stripe.payment'].sudo().get_stripe_config()
        stripe.api_key = config['secret_key']
        base = public_base_url(
            request.httprequest.scheme, request.httprequest.host,
            request.httprequest.headers.get('X-Forwarded-Proto', ''))
        session = stripe.checkout.Session.create(
            mode='payment',
            line_items=[{
                'price_data': {
                    'currency': 'eur', 'unit_amount': cents,
                    'product_data': {'name': '%d AI credits' % credits},
                },
                'quantity': 1,
            }],
            success_url=base + '/ai/credits/success?session_id={CHECKOUT_SESSION_ID}',
            cancel_url=base + '/ai/credits',
            client_reference_id=str(request.env.user.id),
            metadata={'credits': str(credits),
                      'user_id': str(request.env.user.id)},
        )
        return request.redirect(session.url, code=303, local=False)

    @http.route('/ai/credits/success', type='http', auth='user', website=True)
    def credits_success(self, session_id='', **kwargs):
        import stripe
        # Language of the selected website (Odoo strips the /en/ prefix
        # from the path before routing, so the path cannot be used).
        is_en = ((getattr(request, 'lang', None)
                  or request.env.context.get('lang')
                  or request.httprequest.cookies.get('frontend_lang')
                  or '').startswith('en'))
        message = ''
        if session_id:
            try:
                config = request.env['stripe.payment'].sudo(
                ).get_stripe_config()
                stripe.api_key = config['secret_key']
                session = stripe.checkout.Session.retrieve(session_id)
            except Exception:
                _logger.exception('Stripe credits success: retrieve failed')
                session = None
                message = (
                    'Could not confirm the payment yet. '
                    'Reopen this page in a moment.'
                    if is_en else
                    'Ainda não foi possível confirmar o pagamento. '
                    'Reabre esta página daqui a pouco.')
            if session is not None:
                meta = session.get('metadata') or {}
                try:
                    credits = int(meta.get('credits') or 0)
                except (TypeError, ValueError):
                    credits = 0
                pack = CREDIT_PACKS.get(str(credits))
                valid = (
                    session.get('payment_status') == 'paid'
                    and str(meta.get('user_id')) == str(request.env.user.id)
                    and pack is not None and pack[0] == credits
                    and session.get('amount_total') == pack[1]
                    and (session.get('currency') or 'eur') == 'eur')
                if valid:
                    # Idempotent crediting: reopening this URL (e.g. the
                    # https version of a return URL Stripe sent as http)
                    # must credit once, never twice. The advisory lock
                    # also covers two concurrent opens.
                    reason = 'Stripe pack %s' % session_id
                    request.env.cr.execute(
                        'SELECT pg_advisory_xact_lock(hashtext(%s))',
                        (reason,))
                    Move = request.env['carddecks.ai.credit.move'].sudo()
                    if Move.search_count([('reason', '=', reason)]):
                        message = (
                            '+%d credits already added. Thank you!' % credits
                            if is_en else
                            '+%d créditos já adicionados. Obrigado!' % credits)
                    else:
                        account = request.env[
                            'carddecks.ai.credit.account'].get_or_create(
                                request.env.user)
                        account.credit(credits, reason)
                        message = (
                            '+%d credits added. Thank you!' % credits
                            if is_en else
                            '+%d créditos adicionados. Obrigado!' % credits)
                elif session.get('payment_status') != 'paid':
                    message = (
                        'Payment not completed yet; no credits added.'
                        if is_en else
                        'Pagamento ainda não concluído; '
                        'nenhum crédito adicionado.')
                else:
                    _logger.warning(
                        'Stripe credits success: session %s did not '
                        'validate for user %s', session_id,
                        request.env.user.id)
                    message = (
                        'Could not validate this payment. '
                        'Contact us if you were charged.'
                        if is_en else
                        'Não foi possível validar este pagamento. '
                        'Contacta-nos se foste cobrado.')
        account = request.env['carddecks.ai.credit.account'].get_or_create(
            request.env.user)
        return request.render('carddecks_ai.credits_page', {
            'balance': account.balance, 'message': message})

    def _run_background(self, deck_id, user_id, job):
        """Run bulk image generation in a thread with its own cursor."""
        db_name = request.env.cr.dbname
        registry = request.env.registry

        def worker():
            with registry.cursor() as cr:
                env = api.Environment(cr, user_id, {})
                deck = env['carddecks.deck'].sudo().browse(deck_id)
                ctrl = type(self)()
                ctrl._env = env
                try:
                    job(ctrl, deck)
                except Exception:
                    _logger.exception('Background AI images failed')
                    cr.rollback()
                else:
                    cr.commit()

        threading.Thread(target=worker, daemon=True).start()


    @http.route('/deck/<int:deck_id>/audio', type='http', auth='public',
                website=True)
    def deck_audio(self, deck_id, **kwargs):
        env = request.env
        deck = env['carddecks.deck'].sudo().browse(deck_id)
        if not deck.exists():
            return request.not_found()
        # Audio follows deck access: try_out stays public, free/premium
        # need a registered user with the right plan (can_user_access).
        if hasattr(deck, 'can_user_access') and \
                not deck.can_user_access(env.user):
            if env.user._is_public():
                return request.redirect(
                    '/web/login?redirect=/deck/%d/audio' % deck.id)
            return request.redirect('/decks')
        cards = env['carddecks.card'].sudo().search(
            [('deck', '=', deck.id)])
        lang = 'en-US' if (getattr(request, 'lang', None) or env.context.get('lang') or '').startswith('en') \
            else 'pt-PT'
        return request.render('carddecks_ai.audio_playlist_page', {
            'deck': deck, 'cards': cards, 'lang': lang,
            'pause': deck.audio_pause_seconds or 60})
