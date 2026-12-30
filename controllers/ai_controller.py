import json
import logging
import threading
from urllib.parse import quote, urlparse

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
        if not deck.exists() or (deck.creator_user_id.id != env.user.id
                and not env.user.has_group('base.group_system')):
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
        self._cost_notice = ''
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
            try:
                self._cost_notice = env[
                    'carddecks.ai.provider'].cloudflare_cost_notice()
            except Exception:
                _logger.exception('Cloudflare cost notice failed')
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
        if not deck.exists() or (deck.creator_user_id.id != env.user.id
                and not env.user.has_group('base.group_system')):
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
                or (deck.creator_user_id.id != env.user.id
                    and not env.user.has_group('base.group_system'))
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
        if not deck.exists() or (deck.creator_user_id.id != env.user.id
                and not env.user.has_group('base.group_system')):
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
        notice = getattr(self, '_cost_notice', '')
        if notice:
            from urllib.parse import quote
            return request.redirect(
                '/my/deck/%d/edit?ai_notice=%s' % (deck.id, quote(notice)))
        return request.redirect('/my/deck/%d/edit' % deck.id)



    @staticmethod
    def _safe_next(value):
        """Only local return paths; never an open redirect."""
        value = (value or '').strip()
        if not value.startswith('/') or value.startswith('//'):
            return ''
        parsed = urlparse(value)
        if parsed.scheme or parsed.netloc:
            return ''
        return value

    def _credits_context(self, pack='', next_url=''):
        pack = pack if pack in CREDIT_PACKS else ''
        next_url = self._safe_next(next_url)
        if not next_url:
            referer = request.httprequest.referrer or ''
            path = urlparse(referer).path or ''
            if path.startswith('/deck/') and path.endswith('/buy-credits'):
                next_url = path
        if pack:
            request.session['credits_pack'] = pack
        else:
            pack = request.session.get('credits_pack') or ''
            if pack not in CREDIT_PACKS:
                pack = ''
        if next_url:
            request.session['credits_next'] = next_url
        else:
            next_url = self._safe_next(request.session.get('credits_next'))
        return pack, next_url

    @http.route('/ai/credits', type='http', auth='public', website=True)
    def credits_page(self, **kwargs):
        pack, next_url = self._credits_context(
            kwargs.get('pack', ''), kwargs.get('next', ''))
        is_visitor = request.env.user._is_public()
        balance = 0
        if not is_visitor:
            account = request.env['carddecks.ai.credit.account'].get_or_create(
                request.env.user)
            balance = account.balance
        redirect_url = '/ai/credits'
        params = []
        if pack:
            params.append('pack=' + quote(pack))
        if next_url:
            params.append('next=' + quote(next_url, safe='/'))
        if params:
            redirect_url += '?' + '&'.join(params)
        return request.render('carddecks_ai.credits_page', {
            'balance': balance, 'message': '',
            'is_visitor': is_visitor, 'selected_pack': pack,
            'next_url': next_url, 'redirect_url': redirect_url,
            'recaptcha_site_key': request.env['ir.config_parameter'].sudo().get_param('subscription_plans.recaptcha_v2_site_key') or '',
        })


    @http.route('/ai/credits/buy/<string:pack>', type='http', auth='public',
                website=True, methods=['POST'], csrf=True)
    def buy_credits(self, pack, **kwargs):
        import stripe
        pack, next_url = self._credits_context(pack, kwargs.get('next', ''))
        if not pack:
            return request.redirect('/ai/credits')
        if request.env.user._is_public():
            target = '/ai/credits?pack=' + quote(pack)
            if next_url:
                target += '&next=' + quote(next_url, safe='/')
            return request.redirect(target)
        credits, cents = CREDIT_PACKS[pack]
        config = request.env['stripe.payment'].sudo().get_stripe_config()
        stripe.api_key = config['secret_key']
        base = public_base_url(
            request.httprequest.scheme, request.httprequest.host,
            request.httprequest.headers.get('X-Forwarded-Proto', ''))
        # Dynamic payment methods: deliberately NO payment_method_types.
        # Stripe then shows whatever is enabled in the Dashboard
        # (Settings -> Payments -> Payment methods) and eligible for
        # EUR/PT: card (+ Apple Pay/Google Pay/Link wallets), MB WAY
        # and PayPal confirm instantly, which is what credit packs
        # need. Delayed-notification methods are excluded per session:
        # Multibanco (voucher paid hours/days later), SEPA Direct
        # Debit and bank transfer (customer_balance) complete the
        # Checkout Session while payment_status is still 'unpaid' and
        # only settle via checkout.session.async_payment_succeeded
        # webhooks -- which this module does not handle, so credits
        # would never land unless the buyer reopened the success URL.
        # If async methods are ever wanted, add the webhook first,
        # then drop them from this exclusion list.
        params = dict(
            mode='payment',
            line_items=[{
                'price_data': {
                    'currency': 'eur', 'unit_amount': cents,
                    'product_data': {'name': '%d AI credits' % credits},
                },
                'quantity': 1,
            }],
            excluded_payment_method_types=[
                'multibanco', 'sepa_debit', 'customer_balance'],
            # NOT session_id: that name is reserved by Odoo for its
            # own web session and is stripped from controller params,
            # so the Stripe reference never reached credits_success.
            success_url=base + '/ai/credits/success?checkout_session_id={CHECKOUT_SESSION_ID}' + (('&next=' + quote(next_url, safe='/')) if next_url else ''),
            cancel_url=base + '/ai/credits?pack=' + pack + (('&next=' + quote(next_url, safe='/')) if next_url else ''),
            client_reference_id=str(request.env.user.id),
            metadata={'credits': str(credits),
                      'user_id': str(request.env.user.id)},
        )
        try:
            session = stripe.checkout.Session.create(**params)
        except stripe.error.InvalidRequestError as exc:
            # Older Stripe API versions reject
            # excluded_payment_method_types; buying credits must not
            # break over it. The success route still only credits on
            # payment_status == 'paid', so retrying without the
            # exclusion is safe (async methods just stay pending).
            if 'excluded_payment_method_types' not in str(exc):
                raise
            _logger.warning(
                'Stripe API rejected excluded_payment_method_types; '
                'retrying credit-pack checkout without it')
            params.pop('excluded_payment_method_types')
            session = stripe.checkout.Session.create(**params)
        if not request.env['stripe.payment'].sudo(
        ).stripe_livemode_matches(session, config):
            _logger.error(
                'Stripe credit-pack Checkout Session mode mismatch; '
                'refusing redirect')
            return request.redirect('/ai/credits')
        return request.redirect(session.url, code=303, local=False)

    @http.route('/ai/credits/success', type='http', auth='public',
                website=False)
    def credits_success(self, checkout_session_id='', session_id='',
                        **kwargs):
        """Stripe return page: must NEVER 500.

        The buyer lands here straight from Stripe; a bare 500 looks
        like a lost payment. Any unexpected error is logged with its
        traceback and answered with a friendly page telling the buyer
        to reopen the URL (crediting is idempotent, so reopening is
        always safe).
        """
        try:
            return self._credits_success(
                checkout_session_id=checkout_session_id,
                session_id=session_id, **kwargs)
        except Exception:
            _logger.exception('Stripe credits success: unexpected error')
            try:
                request.env.cr.rollback()
            except Exception:
                pass
            try:
                is_en = ((request.httprequest.cookies.get('frontend_lang')
                          or request.httprequest.headers.get(
                              'Accept-Language') or '').startswith('en'))
            except Exception:
                is_en = False
            message = (
                'Something went wrong confirming your payment. '
                'Reopen this page in a moment; if you were charged, '
                'your credits will be added.' if is_en else
                'Algo correu mal a confirmar o pagamento. Reabre esta '
                'página daqui a pouco; se foste cobrado, os créditos '
                'serão adicionados.')
            html = (
                '<!DOCTYPE html><html lang="%s"><head>'
                '<meta charset="utf-8"><title>%s</title></head>'
                '<body style="font-family:sans-serif;background:#FAF2E4;'
                'color:#075F63;text-align:center;padding:3rem 1rem">'
                '<h1>%s</h1><p>%s</p>'
                '<p><a href="/ai/credits">%s</a></p></body></html>'
                % ('en' if is_en else 'pt',
                   'AI credits' if is_en else 'Créditos de IA',
                   'AI credits' if is_en else 'Créditos de IA',
                   message,
                   'See my credits' if is_en else 'Ver os meus créditos'))
            return http.Response(
                html, content_type='text/html; charset=utf-8',
                headers={'Cache-Control': 'no-store'})

    def _credits_success(self, checkout_session_id='', session_id='',
                         **kwargs):
        """Stripe return page: direct 200, never a redirect.

        Deliberately auth='public' + website=False. With auth='user' +
        website=True the only redirects in this flow happen *before*
        this controller runs (login bounce / website lang-or-domain
        canonicalisation), and when the session cookie does not
        follow the buyer back from Stripe (http return URL, cookie
        host/secure mismatch behind the proxy) those layers bounce
        login <-> success until the browser reports "page isn't
        redirecting correctly" -- and the credits never land.

        The payer is taken from the Stripe session metadata (set by
        buy_credits from the logged-in user), not from the browser
        session, so crediting works even with no session at all.
        The unguessable session_id plus paid/amount/pack validation
        and idempotent crediting make this safe to expose.
        """
        import stripe
        from html import escape
        from urllib.parse import parse_qs
        # Resolve the Stripe reference from every source. The old
        # success_url used ?session_id=..., but session_id is Odoo's
        # own web-session parameter name: it is consumed/stripped
        # before controller kwargs are built, so credits_success
        # always saw '' and showed "No payment reference found"
        # (both for the Stripe redirect and for reopening the URL).
        # httprequest.args / the raw query string still carry it.
        # New purchases use checkout_session_id; old URLs keep
        # working via the raw-query fallback below.
        query = parse_qs(
            request.httprequest.query_string.decode(
                'utf-8', 'replace')
            if isinstance(request.httprequest.query_string, bytes)
            else (request.httprequest.query_string or ''))
        candidates = [
            checkout_session_id, session_id,
            kwargs.get('checkout_session_id'), kwargs.get('session_id'),
            (getattr(request, 'params', None) or {}).get('checkout_session_id'),
            (getattr(request, 'params', None) or {}).get('session_id'),
            request.httprequest.args.get('checkout_session_id'),
            request.httprequest.args.get('session_id'),
            request.httprequest.form.get('checkout_session_id'),
            request.httprequest.form.get('session_id'),
            (query.get('checkout_session_id') or [''])[0],
            (query.get('session_id') or [''])[0],
        ]
        session_id = next(
            (str(c).strip() for c in candidates
             if c and str(c).strip()), '')
        if not session_id:
            # Log parameter names only, never values/secrets.
            _logger.warning(
                'Stripe credits success: no checkout reference; '
                'path=%s query_keys=%s kwargs_keys=%s params_keys=%s',
                request.httprequest.path,
                sorted(query.keys()), sorted(kwargs.keys()),
                sorted((getattr(request, 'params', None) or {}).keys()))
        is_en = ((request.httprequest.cookies.get('frontend_lang')
                  or request.httprequest.headers.get('Accept-Language')
                  or '').startswith('en'))
        message = (
            'No payment reference found.' if is_en
            else 'Sem referência de pagamento.')
        balance = None
        next_url = self._safe_next(kwargs.get('next') or request.httprequest.args.get('next') or (query.get('next') or [''])[0])
        if session_id:
            try:
                config = request.env['stripe.payment'].sudo(
                ).get_stripe_config()
                stripe.api_key = config['secret_key']
                session = stripe.checkout.Session.retrieve(session_id)
                # Stripe objects are not dicts and have no .get();
                # normalize so the validation below can use .get().
                if hasattr(session, 'to_dict'):
                    session = session.to_dict()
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
                # Defense in depth: never credit a test session in a
                # live-configured database, or a live session in a
                # test-configured one. (Retrieval with the configured
                # secret key normally already enforces this.)
                mode_matches = request.env['stripe.payment'].sudo(
                ).stripe_livemode_matches(session, config)
                if not mode_matches:
                    _logger.error(
                        'Stripe credits success: livemode mismatch; '
                        'refusing to credit')
                meta = session.get('metadata') or {}
                try:
                    credits = int(meta.get('credits') or 0)
                    payer_id = int(meta.get('user_id') or 0)
                except (TypeError, ValueError):
                    credits, payer_id = 0, 0
                pack = CREDIT_PACKS.get(str(credits))
                payer = request.env['res.users'].sudo().browse(payer_id)
                valid = (
                    mode_matches
                    and session.get('payment_status') == 'paid'
                    and payer.exists()
                    and pack is not None and pack[0] == credits
                    and session.get('amount_total') == pack[1]
                    and (session.get('currency') or 'eur') == 'eur')
                if valid:
                    # Idempotent crediting: reopening this URL must
                    # credit once, never twice. The advisory lock
                    # also covers two concurrent opens.
                    reason = 'Stripe pack %s' % session_id
                    # Explicit sudo everywhere: this route is public,
                    # so the env user may be the public user with no
                    # ACL on credit accounts/moves. Savepoint so a
                    # failure mid-credit rolls back cleanly instead
                    # of leaving a half-written balance/move pair.
                    with request.env.cr.savepoint():
                        request.env.cr.execute(
                            'SELECT pg_advisory_xact_lock(hashtext(%s))',
                            (reason,))
                        Move = request.env[
                            'carddecks.ai.credit.move'].sudo()
                        account = request.env[
                            'carddecks.ai.credit.account'].sudo(
                            ).get_or_create(payer)
                        if Move.search_count([('reason', '=', reason)]):
                            message = (
                                '+%d credits already added. Thank you!'
                                % credits if is_en else
                                '+%d créditos já adicionados. Obrigado!'
                                % credits)
                        else:
                            account.sudo().credit(credits, reason)
                            message = (
                                '+%d credits added. Thank you!' % credits
                                if is_en else
                                '+%d créditos adicionados. Obrigado!'
                                % credits)
                        # Only show the balance to the payer's session.
                        if request.env.user.id == payer.id:
                            balance = account.sudo().balance
                elif session.get('payment_status') != 'paid':
                    # Never credit before 'paid'. A completed session
                    # that is still unpaid means a delayed method
                    # (e.g. Multibanco voucher) awaiting settlement;
                    # those are excluded at checkout creation, but if
                    # one ever gets through, reopening this page after
                    # paying credits it (idempotently).
                    if session.get('status') == 'complete':
                        message = (
                            'Payment pending confirmation; credits '
                            'are added once it confirms. Reopen this '
                            'page after paying.'
                            if is_en else
                            'Pagamento pendente de confirmação; os '
                            'créditos são adicionados quando '
                            'confirmar. Reabre esta página depois '
                            'de pagar.')
                    else:
                        message = (
                            'Payment not completed yet; '
                            'no credits added.'
                            if is_en else
                            'Pagamento ainda não concluído; '
                            'nenhum crédito adicionado.')
                else:
                    _logger.warning(
                        'Stripe credits success: session %s did not '
                        'validate (payer %s)', session_id, payer_id)
                    message = (
                        'Could not validate this payment. '
                        'Contact us if you were charged.'
                        if is_en else
                        'Não foi possível validar este pagamento. '
                        'Contacta-nos se foste cobrado.')
        balance_html = ''
        if balance is not None:
            balance_html = '<p>%s: <strong>%d</strong></p>' % (
                'Balance' if is_en else 'Saldo', balance)
        next_html = ''
        if next_url:
            next_html = ('<p><a href="%s" style="display:inline-block;'
                         'background:#C65D6B;color:#fff;padding:.7rem 1.4rem;'
                         'border-radius:.5rem;text-decoration:none">%s</a></p>'
                         % (escape(next_url, quote=True),
                            'Back to the deck purchase' if is_en else
                            'Voltar à compra do baralho'))
        html = (
            '<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, '
            'initial-scale=1"><title>%s</title></head>'
            '<body style="font-family:sans-serif;background:#FAF2E4;'
            'color:#075F63;text-align:center;padding:3rem 1rem">'
            '<h1>%s</h1><p>%s</p>%s%s'
            '<p><a href="/ai/credits" style="display:inline-block;'
            'background:#075F63;color:#fff;padding:.7rem 1.4rem;'
            'border-radius:.5rem;text-decoration:none">%s</a></p>'
            '</body></html>'
            % ('en' if is_en else 'pt',
               'AI credits' if is_en else 'Créditos de IA',
               'AI credits' if is_en else 'Créditos de IA',
               escape(message), balance_html, next_html,
               'See my credits' if is_en else 'Ver os meus créditos'))
        return http.Response(
            html, content_type='text/html; charset=utf-8',
            headers={'Cache-Control': 'no-store'})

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
        # request.lang is a res.lang record, not a string: use .code.
        _lang = getattr(request, 'lang', None)
        _code = getattr(_lang, 'code', None) \
            or (_lang if isinstance(_lang, str) else None) \
            or env.context.get('lang') or ''
        lang = 'en-US' if isinstance(_code, str) \
            and _code.startswith('en') else 'pt-PT'
        return request.render('carddecks_ai.audio_playlist_page', {
            'deck': deck, 'cards': cards, 'lang': lang,
            'pause': deck.audio_pause_seconds or 60})
