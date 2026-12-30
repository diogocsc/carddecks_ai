# -*- coding: utf-8 -*-
"""Remove the "Backfill AI flags" backend entry points.

From 16.0.1.45.0 the menu, its server action and the AI
Generations list-header button no longer exist in the module
data, and the helper method is gone. Delete the records already
saved in the database (menu first, then the server action it
pointed at, then the inherited tree view carrying the button)
so no orphan menu survives the upgrade. AI flags themselves and
the generation log (including card_id) are untouched.
"""
import logging

_logger = logging.getLogger(__name__)

# (xmlid, model) in deletion order: the menu references the
# server action, so it goes first.
RECORDS = (
    ('menu_backfill_ai_flags', 'ir.ui.menu'),
    ('action_backfill_ai_flags', 'ir.actions.server'),
    ('view_ai_generation_tree_backfill', 'ir.ui.view'),
)


def migrate(cr, version):
    if not version:
        return
    from odoo import SUPERUSER_ID, api
    env = api.Environment(cr, SUPERUSER_ID, {})
    for name, model in RECORDS:
        cr.execute("""
            SELECT res_id FROM ir_model_data
            WHERE module = 'carddecks_ai' AND name = %s AND model = %s
        """, (name, model))
        ids = [row[0] for row in cr.fetchall()]
        if not ids:
            continue
        records = env[model].browse(ids).exists()
        if records:
            records.unlink()
            _logger.info(
                'carddecks_ai 16.0.1.45.0: deleted saved %s '
                'record(s) %s.', model, name)
        # Drop any xmlid row left pointing at a deleted record.
        cr.execute("""
            DELETE FROM ir_model_data
            WHERE module = 'carddecks_ai' AND name = %s AND model = %s
        """, (name, model))
