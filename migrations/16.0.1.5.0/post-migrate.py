# -*- coding: utf-8 -*-
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    try:
        marked = env['carddecks.ai.generation'].action_backfill_ai_flags()
        _logger.info('AI flags backfill on upgrade: %s', marked)
    except Exception:
        _logger.exception('AI flags backfill failed; run it manually from '
                          'Card Decks AI > AI Generations')
