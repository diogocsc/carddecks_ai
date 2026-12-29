"""AI providers. Keys live in ir.config_parameter, never in code.

Config parameters:
  carddecks_ai.text_provider   cursor|openai|anthropic|google
  carddecks_ai.image_provider  cloudflare|openai|google
  carddecks_ai.<provider>_api_key
  carddecks_ai.<provider>_model
"""
import logging

from odoo import models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AiProvider(models.AbstractModel):
    _name = 'carddecks.ai.provider'
    _description = 'AI provider gateway'

    def _param(self, key, default=''):
        return self.env['ir.config_parameter'].sudo().get_param(
            'carddecks_ai.' + key, default)

    def text_provider(self):
        return self._param('text_provider', 'cursor')

    def image_provider(self):
        return self._param('image_provider', 'cloudflare')

    def generate_text(self, prompt):
        provider = self.text_provider()
        key = self._param(provider + '_api_key')
        if not key:
            raise UserError('AI provider %s is not configured.' % provider)
        method = getattr(self, '_text_' + provider, None)
        if not method:
            raise UserError('Unknown AI text provider: %s' % provider)
        return method(prompt, key)

    def _text_cursor(self, prompt, key):
        """Cursor Cloud Agents REST API (no SDK: server Python is 3.9)."""
        import time
        import requests
        headers = {'Authorization': 'Bearer ' + key,
                   'Content-Type': 'application/json'}
        model = self._param('cursor_model', 'composer-2.5')
        resp = requests.post(
            'https://api.cursor.com/v1/agents', headers=headers, timeout=30,
            json={'prompt': {'text': prompt}, 'model': {'id': model}})
        if resp.status_code == 429:
            lang = self.env.context.get('lang') or ''
            if lang.startswith('en'):
                raise UserError(
                    'Daily image limit reached. Please try again tomorrow '
                    '(resets at 00:00 UTC). Your credits were refunded.')
            raise UserError(
                'Limite diário de imagens atingido. Tenta amanhã '
                '(repõe às 00:00 UTC). Os créditos foram repostos.')
        resp.raise_for_status()
        data = resp.json()
        agent = data.get('agent') or {}
        run = data.get('run') or {}
        agent_id = agent.get('id') or data.get('id')
        run_id = run.get('id') or agent.get('latestRunId')
        if not agent_id or not run_id:
            raise UserError('Cursor API: unexpected response %s' % str(data)[:300])
        for _ in range(60):
            time.sleep(5)
            r = requests.get(
                'https://api.cursor.com/v1/agents/%s/runs/%s' % (agent_id, run_id),
                headers=headers, timeout=30)
            r.raise_for_status()
            run = r.json()
            status = (run.get('status') or '').lower()
            if status in ('finished', 'completed', 'succeeded', 'done'):
                result = run.get('result') or run.get('output') or ''
                if isinstance(result, dict):
                    result = result.get('text') or str(result)
                return result
            if status in ('failed', 'error', 'cancelled', 'canceled'):
                raise UserError('Cursor generation %s' % status)
        raise UserError('Cursor generation timed out.')

    def _text_openai(self, prompt, key):
        raise UserError('OpenAI provider: to implement.')

    def _text_anthropic(self, prompt, key):
        raise UserError('Anthropic provider: to implement.')

    def _text_google(self, prompt, key):
        raise UserError('Google provider: to implement.')


    def generate_image(self, prompt):
        """Return base64 PNG/JPEG string."""
        provider = self.image_provider()
        method = getattr(self, '_image_' + provider, None)
        if not method:
            raise UserError('Unknown AI image provider: %s' % provider)
        return method(prompt)

    def _image_cloudflare(self, prompt):
        import base64
        import requests
        account = self._param('cloudflare_account_id')
        token = self._param('cloudflare_api_token')
        if not account or not token:
            raise UserError('Cloudflare image provider is not configured.')
        model = self._param('cloudflare_model',
                            '@cf/black-forest-labs/flux-2-klein-4b')
        url = ('https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s'
               % (account, model))
        headers = {'Authorization': 'Bearer ' + token}
        if 'flux-2' in model:
            resp = requests.post(
                url, headers=headers, timeout=120,
                files={'prompt': (None, prompt),
                       'width': (None, '1024'),
                       'height': (None, '1024')})
        else:
            resp = requests.post(
                url, headers=dict(headers,
                                  **{'Content-Type': 'application/json'}),
                json={'prompt': prompt, 'steps': 4}, timeout=120)
        if resp.status_code == 429:
            detail = ''
            try:
                errors = (resp.json() or {}).get('errors') or []
                detail = '; '.join(
                    '%s (code %s)' % (e.get('message'), e.get('code'))
                    for e in errors if isinstance(e, dict))
            except Exception:
                detail = (resp.text or '')[:200]
            _logger.warning('Cloudflare 429: %s | Retry-After: %s',
                            detail, resp.headers.get('Retry-After'))
            lang = self.env.context.get('lang') or ''
            if lang.startswith('en'):
                raise UserError(
                    'Daily image limit reached. Please try again tomorrow '
                    '(resets at 00:00 UTC). Your credits were refunded. '
                    'Cloudflare said: %s' % (detail or '429 Too Many Requests'))
            raise UserError(
                'Limite diário de imagens atingido. Tenta amanhã '
                '(repõe às 00:00 UTC). Os créditos foram repostos. '
                'A Cloudflare disse: %s' % (detail or '429 Too Many Requests'))
        if resp.status_code >= 400:
            raise UserError('Cloudflare image error %s: %s'
                            % (resp.status_code, (resp.text or '')[:300]))
        if resp.headers.get('Content-Type', '').startswith('image/'):
            return base64.b64encode(resp.content).decode()
        data = resp.json()
        result = data.get('result') or {}
        if result.get('image'):
            return result['image']
        raise UserError('Cloudflare image: unexpected response %s'
                        % str(data)[:300])

    def _image_openai(self, prompt):
        raise UserError('OpenAI image provider: to implement.')

    def _image_google(self, prompt):
        raise UserError('Google image provider: to implement.')


    def upload_image_to_github(self, path, image_b64):
        """Commit image (base64) to the images repo; return raw URL or ''."""
        import requests
        token = self._param('github_token')
        repo = self._param('github_images_repo',
                           'diogocsc/relationalgames_images')
        if not token:
            return ''
        headers = {'Authorization': 'Bearer ' + token,
                   'Accept': 'application/vnd.github+json'}
        url = 'https://api.github.com/repos/%s/contents/%s' % (repo, path)
        sha = None
        existing = requests.get(url, headers=headers, timeout=30)
        if existing.status_code == 200:
            sha = existing.json().get('sha')
        payload = {'message': 'AI image %s' % path, 'content': image_b64}
        if sha:
            payload['sha'] = sha
        resp = requests.put(url, headers=headers, json=payload, timeout=60)
        resp.raise_for_status()
        return ('https://raw.githubusercontent.com/%s/main/%s' % (repo, path))


    # FLUX.2 klein 4B measured ~52 neurons/image; Workers Paid
    # includes 10,000 neurons/day (UTC), overage is billed.
    CF_NEURONS_PER_IMAGE = 52
    CF_INCLUDED_NEURONS_DAY = 10000

    def cloudflare_neurons_today(self):
        """Estimated neurons used today (UTC) from generation log."""
        from datetime import datetime, time
        start = datetime.combine(datetime.utcnow().date(), time.min)
        count = self.env['carddecks.ai.generation'].sudo().search_count([
            ('provider', '=', 'cloudflare'), ('state', '=', 'done'),
            ('create_date', '>=', start.strftime('%Y-%m-%d %H:%M:%S'))])
        used = count * self.CF_NEURONS_PER_IMAGE
        left = max(0, self.CF_INCLUDED_NEURONS_DAY - used)
        return {'images_today': count, 'neurons_used_est': used,
                'neurons_left_est': left,
                'images_left_est': left // self.CF_NEURONS_PER_IMAGE,
                'over_included': used >= self.CF_INCLUDED_NEURONS_DAY}

    def cloudflare_cost_notice(self):
        """If today's estimate passed the included neurons, warn the
        user (PT/EN) and email admins once per day. Returns notice."""
        if self.image_provider() != 'cloudflare':
            return ''
        cf = self.cloudflare_neurons_today()
        if not cf['over_included']:
            return ''
        lang = (self.env.context.get('lang') or '')
        notice = (
            'Note: today\'s included image-generation allowance is '
            'used up, so generating images now has a cost for the '
            'platform. You can keep generating with your credits — '
            'thank you for using them thoughtfully.'
            if lang.startswith('en') else
            'Nota: a quota diária incluída de geração de imagens já '
            'foi usada, por isso gerar imagens agora tem custo para '
            'a plataforma. Podes continuar a gerar com os teus '
            'créditos — obrigado por os usares com ponderação.')
        # Admin email once per UTC day.
        from datetime import datetime
        today = datetime.utcnow().date().isoformat()
        ICP = self.env['ir.config_parameter'].sudo()
        if ICP.get_param('carddecks_ai.cf_overage_email_date') != today:
            ICP.set_param('carddecks_ai.cf_overage_email_date', today)
            admins = self.env.ref('base.group_system').sudo().users
            emails = [u.email for u in admins if u.email]
            if emails:
                self.env['mail.mail'].sudo().create({
                    'subject': 'Relational Games: Cloudflare image '
                               'allowance exceeded today',
                    'body_html': '<p>Estimated Cloudflare neurons today: '
                                 '%s (included: %s), from %s images. '
                                 'Further image generation today is '
                                 'billed as overage. Users are being '
                                 'shown a transparency notice.</p>'
                                 % (cf['neurons_used_est'],
                                    self.CF_INCLUDED_NEURONS_DAY,
                                    cf['images_today']),
                    'email_to': ','.join(emails),
                }).send()
        return notice
