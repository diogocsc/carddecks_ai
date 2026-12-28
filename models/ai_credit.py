from odoo import api, fields, models
from odoo.exceptions import UserError


class AiCreditAccount(models.Model):
    _name = 'carddecks.ai.credit.account'
    _description = 'AI credit account'

    user_id = fields.Many2one('res.users', required=True, index=True)
    balance = fields.Integer(default=0)
    monthly_allowance = fields.Integer(default=300)
    last_allowance_date = fields.Date()

    _sql_constraints = [
        ('user_unique', 'unique(user_id)', 'One AI credit account per user.'),
    ]

    @api.model
    def get_or_create(self, user):
        account = self.sudo().search([('user_id', '=', user.id)], limit=1)
        if not account:
            account = self.sudo().create({'user_id': user.id})
        return account

    def debit(self, amount, reason):
        self.ensure_one()
        if amount <= 0:
            return
        if self.balance < amount:
            raise UserError('Insufficient AI credits.')
        self.balance -= amount
        self.env['carddecks.ai.credit.move'].sudo().create({
            'account_id': self.id, 'amount': -amount, 'reason': reason,
        })

    def credit(self, amount, reason):
        self.ensure_one()
        if amount <= 0:
            return
        self.balance += amount
        self.env['carddecks.ai.credit.move'].sudo().create({
            'account_id': self.id, 'amount': amount, 'reason': reason,
        })


class AiCreditMove(models.Model):
    _name = 'carddecks.ai.credit.move'
    _description = 'AI credit movement'
    _order = 'create_date desc'

    account_id = fields.Many2one('carddecks.ai.credit.account', required=True, index=True)
    amount = fields.Integer(required=True)
    reason = fields.Char()
