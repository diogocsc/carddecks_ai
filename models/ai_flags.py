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
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Decks known to have been created with AI outside the generation log
# (created by Muse, texts + illustrations). Matched by name, not by ID,
# because IDs differ between staging and production. Nothing else is
# backfilled without evidence from the generation log.
KNOWN_AI_DECK_NAMES = [
    'Passagem de Ano',
    "New Year's Eve",
    'Descobre o teu Propósito',
    'Discover Your Purpose',
]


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


class AiGenerationBackfill(models.Model):
    _inherit = 'carddecks.ai.generation'

    card_id = fields.Many2one('carddecks.card', string='Card')

    @api.model
    def action_backfill_ai_flags(self):
        """Mark existing decks/cards from the generation log + known decks.

        Conservative and idempotent: only evidence from done generations
        (kind deck/cover/card_image with a deck, card_image with a card)
        and the known AI decks above. Extra-cards generations do not mark
        anything: the log does not say which cards they created.
        Returns a summary dict; safe to run repeatedly (admin button in
        Card Decks AI > AI Generations, and the 16.0.1.5.0 migration).
        """
        Deck = self.env['carddecks.deck'].sudo()
        marked = {'decks': 0, 'covers': 0, 'cards': 0, 'card_images': 0}

        gens = self.sudo().search([
            ('state', '=', 'done'), ('deck_id', '!=', False)])
        for gen in gens:
            deck = gen.deck_id
            if gen.kind == 'deck':
                if not deck.ai_generated:
                    deck.ai_generated = True
                    marked['decks'] += 1
                # Cards present now were (mostly) created by that
                # generation; cards added manually afterwards would be
                # over-marked. Accepted limitation, documented in README.
                todo = deck.cards.filtered(lambda c: not c.ai_generated)
                if todo:
                    todo.write({'ai_generated': True})
                    marked['cards'] += len(todo)
            elif gen.kind == 'cover':
                if not deck.ai_cover_generated:
                    deck.ai_cover_generated = True
                    marked['covers'] += 1
            elif gen.kind == 'card_image' and gen.card_id:
                if not gen.card_id.ai_image_generated:
                    gen.card_id.ai_image_generated = True
                    marked['card_images'] += 1

        for name in KNOWN_AI_DECK_NAMES:
            for deck in Deck.search([('name', '=', name)]):
                vals = {}
                if not deck.ai_generated:
                    vals['ai_generated'] = True
                    marked['decks'] += 1
                if not deck.ai_cover_generated:
                    vals['ai_cover_generated'] = True
                    marked['covers'] += 1
                if vals:
                    deck.write(vals)
                todo = deck.cards.filtered(lambda c: not c.ai_generated)
                if todo:
                    todo.write({'ai_generated': True})
                    marked['cards'] += len(todo)
                with_img = deck.cards.filtered(
                    lambda c: (c.url or c.image)
                    and not c.ai_image_generated)
                if with_img:
                    with_img.write({'ai_image_generated': True})
                    marked['card_images'] += len(with_img)

        _logger.info('AI flags backfill: %s', marked)
        return marked
