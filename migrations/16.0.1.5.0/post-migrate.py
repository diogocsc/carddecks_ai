# -*- coding: utf-8 -*-
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    generation = env['carddecks.ai.generation']
    # The backfill helper was removed in 16.0.1.45.0 (menu/action
    # dropped); upgrading straight past it must not fail here.
    if not hasattr(generation, 'action_backfill_ai_flags'):
        _logger.info('AI flags backfill helper removed; skipping.')
        return
    try:
        marked = generation.action_backfill_ai_flags()
        _logger.info('AI flags backfill on upgrade: %s', marked)
    except Exception:
        _logger.exception('AI flags backfill failed')
