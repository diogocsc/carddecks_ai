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
        try:
            from cursor_sdk import Agent, AgentOptions, CloudAgentOptions
        except ImportError:
            raise UserError('cursor-sdk is not installed on the server.')
        model = self._param('cursor_model', 'composer-2.5')
        result = Agent.prompt(
            prompt,
            AgentOptions(api_key=key, model=model,
                         cloud=CloudAgentOptions(repos=[])),
        )
        if getattr(result, 'status', '') != 'finished' and not getattr(result, 'result', None):
            raise UserError('Cursor generation failed: %s' % getattr(result, 'status', 'unknown'))
        return result.result

    def _text_openai(self, prompt, key):
        raise UserError('OpenAI provider: to implement.')

    def _text_anthropic(self, prompt, key):
        raise UserError('Anthropic provider: to implement.')

    def _text_google(self, prompt, key):
        raise UserError('Google provider: to implement.')
