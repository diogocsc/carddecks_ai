from odoo import fields, models


class AiGeneration(models.Model):
    _name = 'carddecks.ai.generation'
    _description = 'AI generation request'
    _order = 'create_date desc'

    user_id = fields.Many2one('res.users', required=True, index=True)
    kind = fields.Selection([
        ('deck', 'Deck'), ('cards', 'Extra cards'),
        ('cover', 'Cover image'), ('card_image', 'Card image'),
        ('rewrite', 'Rewrite card'),
        ('translation', 'Translate deck'),
    ], required=True)
    provider = fields.Char()
    model_name = fields.Char()
    prompt = fields.Text()
    state = fields.Selection([
        ('draft', 'Draft'), ('running', 'Running'),
        ('done', 'Done'), ('failed', 'Failed'),
    ], default='draft')
    credits = fields.Integer(default=0)
    # Measured cost/impact registry. Only what is actually
    # measured is recorded: credits charged, provider calls,
    # duration, prompt/output size, and for Cloudflare images
    # the measured ~52 neurons/image (CF_NEURONS_PER_IMAGE).
    # No kWh/CO2 figure is invented: providers do not report
    # energy per call, so impact_note says what is unknown.
    api_calls = fields.Integer(
        string='Provider Calls', default=0,
        help='Generation calls made to the provider (polling '
             'calls of async providers are not counted).')
    neurons_estimate = fields.Integer(
        string='Neurons (est.)', default=0,
        help='Cloudflare Workers AI neurons, estimated from the '
             'measured per-image figure. 0 = not applicable or '
             'not reported by the provider.')
    duration_seconds = fields.Float(digits=(10, 2))
    prompt_chars = fields.Integer(default=0)
    output_chars = fields.Integer(default=0)
    credits_refunded = fields.Boolean(default=False)
    cost_estimate = fields.Float(
        digits=(12, 6),
        help='Marginal provider cost estimate in USD where a '
             'published per-unit price exists (Cloudflare '
             'overage $0.011/1,000 neurons); 0 when unknown or '
             'inside an included allowance.')
    impact_note = fields.Char(
        help='What was measured vs not reported (e.g. energy '
             'per call is not reported by the provider).')
    deck_id = fields.Many2one('carddecks.deck')
    error = fields.Text()
