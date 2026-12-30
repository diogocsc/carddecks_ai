# -*- coding: utf-8 -*-
"""AI-content flags for decks and cards.

Decision (29 Dec 2026): granular flags instead of one blanket flag, so the
badge tooltip can say exactly what was made with AI.

- ``deck.ai_generated``: the deck itself (name/description/cards) was
  generated with AI. Listing/detail badge "IA/AI", tooltip
  "Criado com IA / Created with AI".
- ``deck.ai_cover_generated``: only the cover image was generated with AI.
  Badge still shows (the cover is what visitors see), tooltip
  "Capa criada com IA / Cover created with AI", plus a note on the deck page.
- ``card.ai_generated``: the card text was generated with AI.
- ``card.ai_image_generated``: only the card image was generated with AI.
  Card badge tooltip distinguishes text / image / both.

A manual deck that later receives AI cards is NOT marked ai_generated; the
deck page shows "Contém N cartas criadas com IA" via ``ai_cards_count``.
"""
from odoo import api, fields, models


class CardDeckAiFlags(models.Model):
    _inherit = 'carddecks.deck'

    ai_generated = fields.Boolean(
        string='Created with AI', default=False, index=True,
        help='Deck content (name/description/cards) generated with AI.')
    ai_cover_generated = fields.Boolean(
        string='Cover created with AI', default=False,
        help='Cover image generated with AI.')
    ai_cards_count = fields.Integer(
        string='AI cards', compute='_compute_ai_cards_count',
        help='Cards whose text or image was generated with AI.')

    @api.depends('cards.ai_generated', 'cards.ai_image_generated')
    def _compute_ai_cards_count(self):
        for deck in self:
            deck.ai_cards_count = len(deck.cards.filtered(
                lambda c: c.ai_generated or c.ai_image_generated))


class CardAiFlags(models.Model):
    _inherit = 'carddecks.card'

    ai_generated = fields.Boolean(
        string='Created with AI', default=False, index=True,
        help='Card text generated with AI.')
    ai_image_generated = fields.Boolean(
        string='Image created with AI', default=False,
        help='Card image generated with AI.')


class AiGenerationCardLink(models.Model):
    _inherit = 'carddecks.ai.generation'

    # Which card a card-image generation produced (generation log).
    card_id = fields.Many2one('carddecks.card', string='Card')
