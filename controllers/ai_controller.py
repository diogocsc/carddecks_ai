import json
import logging
import threading
import time

from odoo import api, http
from odoo.http import request

_logger = logging.getLogger(__name__)

CREDITS_PER_DECK = {12: 10, 24: 20, 36: 28, 48: 35}

# Translating existing cards is cheaper than generating new
# ones: credits by card count, one provider call per chunk.
TRANSLATE_CHUNK = 40


def _translate_credits(card_count):
    for limit, credits in ((12, 5), (24, 10), (36, 15), (48, 20)):
        if card_count <= limit:
            return credits
    return 20 + 10 * ((card_count - 48 + 23) // 24)



class AiController(http.Controller):

    def _premium_redirect(self):
        user = request.env.user
        if user.has_group('base.group_system'):
            return None
        if request.env['user.subscription'].sudo().user_has_premium_access(user.id):
            return None
        return request.redirect('/subscription?ai_premium=1')

    def _impact_vals(self, env, kind, started, prompt='',
                     output='', refunded=False, api_calls=1):
        """Measured cost/impact for the generation registry.

        Records only what is measured: 1 provider generation
        call, duration, prompt/output characters, credits (on
        the record) and, for Cloudflare images, neurons from
        the measured per-image figure plus the marginal overage
        price. Energy (kWh/CO2) per call is not reported by the
        providers, so it is stated as unknown, never invented.
        """
        provider_model = env['carddecks.ai.provider']
        is_image = kind in ('cover', 'card_image')
        provider = (provider_model.image_provider() if is_image
                    else provider_model.text_provider())
        neurons = 0
        cost = 0.0
        if is_image and provider == 'cloudflare':
            neurons = provider_model.CF_NEURONS_PER_IMAGE
            # Published overage price $0.011/1,000 neurons;
            # inside the daily included allowance the marginal
            # cost is 0, so this is an upper-bound estimate.
            cost = neurons * 0.011 / 1000.0
            note = ('neurons estimated from measured %d/image; '
                    'energy per call not reported by provider'
                    % neurons)
        elif is_image:
            note = ('provider does not report neurons/energy '
                    'per call')
        else:
            note = ('provider does not report tokens/energy '
                    'per call; prompt/output characters '
                    'measured instead')
        model_name = ''
        try:
            model_name = provider_model._param(
                ('cloudflare_model' if provider == 'cloudflare'
                 else provider + '_model'), '')
        except Exception:
            pass
        return {
            'provider': provider,
            'model_name': model_name,
            'api_calls': api_calls,
            'neurons_estimate': neurons,
            'duration_seconds': round(time.time() - started, 2),
            'prompt_chars': len(prompt or ''),
            'output_chars': len(output or ''),
            'credits_refunded': refunded,
            'cost_estimate': cost,
            'impact_note': note,
        }

    @http.route('/ai/drawing-lessons', type='http', auth='user',
                website=True, methods=['GET'], csrf=False)
    def drawing_lessons(self, **kwargs):
        """Config for the "draw it yourself" popup.

        Settings -> Card Decks AI -> Drawing Lessons Popup.
        Only http(s) lesson URLs are returned.
        """
        ICP = request.env['ir.config_parameter'].sudo()
        enabled = ICP.get_param(
            'carddecks_ai.drawing_popup_enabled', 'True')
        raw = ICP.get_param(
            'carddecks_ai.drawing_lessons',
            'Drawabox | https://drawabox.com/\n'
            'Ctrl+Paint | https://www.ctrlpaint.com/')
        lessons = []
        for line in (raw or '').splitlines():
            if '|' not in line:
                continue
            name, url = [part.strip()
                         for part in line.split('|', 1)]
            if name and (url.startswith('https://')
                         or url.startswith('http://')):
                lessons.append({'name': name, 'url': url})
        return request.make_response(
            json.dumps({
                'enabled': str(enabled).lower()
                           not in ('false', '0', ''),
                'lessons': lessons}),
            headers=[('Content-Type', 'application/json')])

    @http.route('/ai/generate', type='http', auth='user', website=True)
    def generate_page(self, **kwargs):
        redirect = self._premium_redirect()
        if redirect:
            return redirect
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
        redirect = self._premium_redirect()
        if redirect:
            return redirect
        env = request.env
        count = int(count) if str(count).isdigit() else 24
        credits = CREDITS_PER_DECK.get(count, 20)
        account = env['carddecks.ai.credit.account'].get_or_create(env.user)
        generation = env['carddecks.ai.generation'].sudo().create({
            'user_id': env.user.id, 'kind': 'deck', 'credits': credits,
            'prompt': theme, 'state': 'running',
        })
        started = time.time()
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
            generation.write(dict(
                {'state': 'done', 'deck_id': deck.id},
                **self._impact_vals(env, 'deck', started,
                                    prompt, text)))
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
            generation.write(dict(
                {'state': 'failed', 'error': str(e)},
                **self._impact_vals(env, 'deck', started,
                                    refunded=True)))
            return request.redirect('/ai/generate?error=' + str(e)[:200])


    @http.route('/ai/generate/cards/<int:deck_id>', type='http', auth='user',
                website=True, methods=['POST'], csrf=True)
    def generate_more_cards(self, deck_id, count='12', tone='mixed', lang='pt', **kwargs):
        redirect = self._premium_redirect()
        if redirect:
            return redirect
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
        started = time.time()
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
            generation.write(dict(
                {'state': 'done'},
                **self._impact_vals(env, 'cards', started,
                                    prompt, text)))
        except Exception as e:
            _logger.exception('AI more-cards generation failed')
            try:
                account.credit(credits, 'Refund failed generation')
            except Exception:
                pass
            generation.write(dict(
                {'state': 'failed', 'error': str(e)},
                **self._impact_vals(env, 'cards', started,
                                    refunded=True)))
        return request.redirect('/my/deck/%d/edit' % deck.id)



    def _installed_languages(self):
        """Languages installed on this website (all active if none).

        Same rule as the deck editor's language checkboxes: only
        these may be source/target of a translation.
        """
        langs = request.website.sudo().language_ids.filtered('active') \
            if getattr(request, 'website', None) else None
        if not langs:
            langs = request.env['res.lang'].sudo().search(
                [('active', '=', True)], order='id')
        return langs

    @http.route('/ai/translate/deck/<int:deck_id>', type='http',
                auth='user', website=True, methods=['POST'],
                csrf=True)
    def translate_deck(self, deck_id, source_lang='', target_lang='',
                       **kwargs):
        """Translate every card of a deck in one go (chunked calls).

        Source texts are read in source_lang and never written;
        only the target_lang translations of card text/source and
        deck name/description are overwritten. All provider calls
        finish and validate before anything is written, so a
        failure leaves the deck untouched and refunds credits.
        Writing card texts follows the normal governance: a
        published non-admin deck returns to approval.
        """
        redirect = self._premium_redirect()
        if redirect:
            return redirect
        env = request.env
        is_en = (request.context.get('lang') or '').startswith('en')
        deck = env['carddecks.deck'].sudo().browse(deck_id)
        if not deck.exists() or (deck.creator_user_id.id != env.user.id
                and not env.user.has_group('base.group_system')):
            return request.redirect('/my/decks')
        installed = self._installed_languages()
        source = installed.filtered(lambda l: l.code == source_lang)
        target = installed.filtered(lambda l: l.code == target_lang)
        if not source or not target or source == target:
            self._last_error = (
                'Choose two different installed languages to '
                'translate between.' if is_en else
                'Escolhe duas línguas instaladas diferentes para '
                'traduzir.')
            return self._edit_redirect(deck)
        cards = env['carddecks.card'].sudo().search(
            [('deck', '=', deck.id)], order='id')
        if not cards:
            self._last_error = (
                'This deck has no cards to translate.' if is_en
                else 'Este baralho não tem cartas para traduzir.')
            return self._edit_redirect(deck)
        credits = _translate_credits(len(cards))
        account = env['carddecks.ai.credit.account'].get_or_create(
            env.user)
        generation = env['carddecks.ai.generation'].sudo().create({
            'user_id': env.user.id, 'kind': 'translation',
            'credits': credits, 'deck_id': deck.id,
            'prompt': 'Translate deck %s: %s -> %s (%d cards)'
                      % (deck.id, source.code, target.code,
                         len(cards)),
            'state': 'running',
        })
        started = time.time()
        prompts, outputs = [], []
        try:
            account.debit(credits, 'Translate deck: %s'
                          % deck.name[:80])
            src_deck = deck.with_context(lang=source.code)
            payload_cards = []
            for card in cards:
                src = card.with_context(lang=source.code)
                payload_cards.append({
                    'text': src.cardText or '',
                    'source': src.source or '',
                })
            translated = []
            deck_name = deck_description = None
            chunks = [payload_cards[i:i + TRANSLATE_CHUNK]
                      for i in range(0, len(payload_cards),
                                     TRANSLATE_CHUNK)]
            for index, chunk in enumerate(chunks):
                payload = {'cards': chunk}
                if index == 0:
                    payload['deck'] = {
                        'name': src_deck.name or '',
                        'description': src_deck.description or '',
                    }
                prompt = (
                    'Translate from %s (%s) to %s (%s). These are '
                    'conversation card deck texts: keep the warm, '
                    'open-ended tone, keep questions as questions. '
                    'Never translate or alter URLs, brand names '
                    '(e.g. Papo a Papo, Relational Games) or '
                    'placeholders; a "source" that is only a URL '
                    'stays exactly as it is. Reply ONLY with JSON '
                    'with exactly the same structure and the same '
                    'number of cards, in the same order: %s'
                    % (source.name, source.code, target.name,
                       target.code, json.dumps(payload,
                                               ensure_ascii=False)))
                prompts.append(prompt)
                text = env['carddecks.ai.provider'].generate_text(
                    prompt)
                outputs.append(text)
                data = json.loads(
                    text[text.index('{'):text.rindex('}') + 1])
                got = data.get('cards') or []
                if len(got) != len(chunk) or any(
                        not (c.get('text') or '').strip()
                        for c in got):
                    raise ValueError(
                        'Translation returned %d of %d cards'
                        % (len(got), len(chunk)))
                translated.extend(got)
                if index == 0:
                    deck_data = data.get('deck') or {}
                    deck_name = (deck_data.get('name')
                                 or '').strip() or None
                    deck_description = (
                        deck_data.get('description')
                        or '').strip() or None
            # Every call validated: only now write, target only.
            for card, got in zip(cards, translated):
                card.with_context(lang=target.code).write({
                    'cardText': got['text'].strip(),
                    'source': (got.get('source') or '').strip()
                              or False,
                })
            deck_vals = {}
            if deck_name:
                deck_vals['name'] = deck_name
            if deck_description:
                deck_vals['description'] = deck_description
            if deck_vals:
                deck.with_context(lang=target.code).write(deck_vals)
            # A deck restricted to other languages becomes
            # available in the language just translated into.
            if deck.language_ids and target.id not in \
                    deck.language_ids.ids:
                deck.write({'language_ids': [(4, target.id)]})
            generation.write(dict(
                {'state': 'done'},
                **self._impact_vals(
                    env, 'translation', started,
                    '\n'.join(prompts), '\n'.join(outputs),
                    api_calls=len(chunks))))
            self._cost_notice = (
                '%d cards translated to %s. The %s originals '
                'were kept.' % (len(cards), target.name,
                                source.name)) if is_en else (
                '%d cartas traduzidas para %s. Os originais em '
                '%s foram mantidos.' % (len(cards), target.name,
                                        source.name))
        except Exception as e:
            _logger.exception('AI deck translation failed')
            try:
                account.credit(credits, 'Refund failed generation')
            except Exception:
                pass
            generation.write(dict(
                {'state': 'failed', 'error': str(e)},
                **self._impact_vals(
                    env, 'translation', started,
                    '\n'.join(prompts), '\n'.join(outputs),
                    refunded=True,
                    api_calls=max(1, len(outputs)))))
            self._last_error = str(e)
        return self._edit_redirect(deck)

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
        started = time.time()
        debited = False
        applied = False
        try:
            account.debit(credits, '%s: %s' % (kind, deck.name[:80]))
            debited = True
            image_b64 = env['carddecks.ai.provider'].generate_image(prompt)
            apply(image_b64)
            applied = True
            generation.write(dict(
                {'state': 'done'},
                **self._impact_vals(env, kind, started, prompt,
                                    image_b64)))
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
                generation.write(dict(
                    {'state': 'done',
                     'error': 'post-apply: %s' % e},
                    **self._impact_vals(env, kind, started,
                                        prompt)))
                if getattr(self, '_env', None):
                    env.cr.commit()
                return
            if debited:
                try:
                    account.credit(credits, 'Refund failed generation')
                except Exception:
                    pass
            generation.write(dict(
                {'state': 'failed', 'error': str(e)},
                **self._impact_vals(env, kind, started, prompt,
                                    refunded=debited)))
            self._last_error = str(e)

    @http.route('/ai/generate/cover/<int:deck_id>', type='http', auth='user',
                website=True, methods=['POST'], csrf=True)
    def generate_cover(self, deck_id, **kwargs):
        redirect = self._premium_redirect()
        if redirect:
            return redirect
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
    def generate_card_image(self, deck_id, card_id, return_to=None, **kwargs):
        redirect = self._premium_redirect()
        if redirect:
            return redirect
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
        if return_to == 'card':
            return self._card_edit_redirect(deck, card)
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
        redirect = self._premium_redirect()
        if redirect:
            return redirect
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


    def _card_edit_redirect(self, deck, card):
        error = getattr(self, '_last_error', '')
        if error:
            from urllib.parse import quote
            return request.redirect(
                '/my/deck/%d/card/%d/edit?ai_error=%s' % (
                    deck.id, card.id, quote(error[:300])))
        notice = getattr(self, '_cost_notice', '')
        if notice:
            from urllib.parse import quote
            return request.redirect(
                '/my/deck/%d/card/%d/edit?ai_notice=%s' % (
                    deck.id, card.id, quote(notice)))
        return request.redirect(
            '/my/deck/%d/card/%d/edit' % (deck.id, card.id))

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
