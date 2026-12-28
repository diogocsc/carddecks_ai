from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    carddecks_ai_text_provider = fields.Selection([
        ('cursor', 'Cursor'), ('openai', 'OpenAI (ChatGPT)'),
        ('anthropic', 'Anthropic (Claude)'), ('google', 'Google (Gemini)'),
    ], string='AI Text Provider', default='cursor',
        config_parameter='carddecks_ai.text_provider')
    carddecks_ai_image_provider = fields.Selection([
        ('openai', 'OpenAI'), ('google', 'Google (Gemini)'),
    ], string='AI Image Provider', default='openai',
        config_parameter='carddecks_ai.image_provider')
    carddecks_ai_cursor_api_key = fields.Char(
        string='Cursor API Key', config_parameter='carddecks_ai.cursor_api_key')
    carddecks_ai_cursor_model = fields.Char(
        string='Cursor Model', default='composer-2.5',
        config_parameter='carddecks_ai.cursor_model')
    carddecks_ai_openai_api_key = fields.Char(
        string='OpenAI API Key', config_parameter='carddecks_ai.openai_api_key')
    carddecks_ai_anthropic_api_key = fields.Char(
        string='Anthropic API Key', config_parameter='carddecks_ai.anthropic_api_key')
    carddecks_ai_google_api_key = fields.Char(
        string='Google API Key', config_parameter='carddecks_ai.google_api_key')
