# -*- coding: utf-8 -*-
"""Log of print-shop PDF exports (who downloaded which deck, when).

One record per successful export, including owner/admin downloads.
Refused attempts (visitor, private deck) are not logged.
Admin-only visibility (base.group_system) via ACL + record rule.
"""
from odoo import fields, models


class PdfDownload(models.Model):
    _name = 'carddecks.pdf.download'
    _description = 'Print-shop PDF download'
    _order = 'create_date desc'

    user_id = fields.Many2one(
        'res.users', string='User', required=True, index=True,
        ondelete='set null')
    deck_id = fields.Many2one(
        'carddecks.deck', string='Deck', required=True, index=True,
        ondelete='set null')
    deck_name = fields.Char(string='Deck name')
    lang = fields.Char(string='Language')
    with_crop_marks = fields.Boolean(string='Crop marks')
    card_count = fields.Integer(string='Cards')
