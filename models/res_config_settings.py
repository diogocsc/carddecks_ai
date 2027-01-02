from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    carddecks_ai_text_provider = fields.Selection([
        ('cursor', 'Cursor'), ('openai', 'OpenAI (ChatGPT)'),
        ('anthropic', 'Anthropic (Claude)'), ('google', 'Google (Gemini)'),
    ], string='AI Text Provider', default='cursor',
        config_parameter='carddecks_ai.text_provider')
    carddecks_ai_image_provider = fields.Selection([
        ('cloudflare', 'Cloudflare Workers AI (free tier)'),
        ('openai', 'OpenAI'), ('google', 'Google (Gemini)'),
    ], string='AI Image Provider', default='cloudflare',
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
    carddecks_ai_cloudflare_account_id = fields.Char(
        string='Cloudflare Account ID',
        config_parameter='carddecks_ai.cloudflare_account_id')
    carddecks_ai_cloudflare_api_token = fields.Char(
        string='Cloudflare API Token',
        config_parameter='carddecks_ai.cloudflare_api_token')
    carddecks_ai_cloudflare_model = fields.Char(
        string='Cloudflare Image Model',
        default='@cf/black-forest-labs/flux-2-klein-4b',
        config_parameter='carddecks_ai.cloudflare_model')

    # "Draw it yourself" popup before AI image generation:
    # free drawing lessons offered instead of generating.
    carddecks_ai_drawing_popup_enabled = fields.Boolean(
        string='Drawing Lessons Popup',
        default=True,
        config_parameter='carddecks_ai.drawing_popup_enabled',
        help='Show free drawing lessons before generating a '
             'cover/card image with AI.')
    carddecks_ai_drawing_lessons = fields.Char(
        string='Free Drawing Lessons',
        default='Drawabox | https://drawabox.com/\n'
                'Ctrl+Paint | https://www.ctrlpaint.com/',
        config_parameter='carddecks_ai.drawing_lessons',
        help='One lesson per line: Name | URL. Defaults are '
             'free lessons. Empty = no lessons listed.')
