"""AI providers. Keys live in ir.config_parameter, never in code.

Config parameters:
  carddecks_ai.text_provider   cursor|openai|anthropic|google
  carddecks_ai.image_provider  openai|google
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
        return self._param('image_provider', 'openai')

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
