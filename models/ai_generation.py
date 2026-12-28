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
    ], required=True)
    provider = fields.Char()
    model_name = fields.Char()
    prompt = fields.Text()
    state = fields.Selection([
        ('draft', 'Draft'), ('running', 'Running'),
        ('done', 'Done'), ('failed', 'Failed'),
    ], default='draft')
    credits = fields.Integer(default=0)
    cost_estimate = fields.Float(digits=(10, 4))
    deck_id = fields.Many2one('carddecks.deck')
    error = fields.Text()
