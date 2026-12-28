from odoo import fields, models


class DeckAudio(models.Model):
    _inherit = 'carddecks.deck'

    audio_pause_seconds = fields.Integer(
        string='Audio pause (seconds)', default=60,
        help='Pause between cards in audio playlist mode.')
