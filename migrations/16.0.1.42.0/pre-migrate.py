# -*- coding: utf-8 -*-
"""Swap the print-shop PDF feature from carddecks_ai to carddecks_print.

From 16.0.1.42.0 carddecks_ai no longer contains the PDF code and
depends on carddecks_print, so one upgrade of carddecks_ai installs
carddecks_print (dependencies load first) and then upgrades
carddecks_ai, with no window where the PDF models/routes are gone.
The download log table (carddecks_pdf_download), the ranking view
and the card_back_* columns keep their names and data; model/field
xmlids are left to the registry reflect.

Ownership of the PDF views/templates, actions, menus, rules and
ACLs is normally already reassigned by carddecks_print's pre-init
hook, before its data load updates those records.  This migration
is the idempotent safety net for the other orders:

- carddecks_ai copies with no carddecks_print copy yet are
  reassigned here (and noupdate cleared);
- if carddecks_print was already installed alongside an old
  carddecks_ai (duplicate records), the stale carddecks_ai copies
  are deleted, menus first, then actions, views, rules, ACLs;
- stale translated arch copies of the PDF views are backed up and
  dropped (same issue as migrations 16.0.1.37.0/39.0).

Fresh installs (version is None) do nothing: carddecks_print, as a
dependency, creates everything itself.

Keep XMLIDS in sync with carddecks_print/hooks.py.
"""
import logging

_logger = logging.getLogger(__name__)

OLD_MODULE = 'carddecks_ai'
NEW_MODULE = 'carddecks_print'
SWAP_VERSION = '16.0.1.42.0'
BACKUP_TABLE = 'carddecks_ai_view_arch_backup'

VIEW_XMLIDS = (
    'view_pdf_download_tree',
    'view_pdf_download_search',
    'view_pdf_download_ranking_tree',
    'view_pdf_download_ranking_search',
    'deck_list_print_pdf_button',
    'deck_detail_print_pdf_button',
    'my_decks_print_pdf_button',
)
XMLIDS = VIEW_XMLIDS + (
    'action_pdf_download',
    'action_pdf_download_ranking',
    'menu_pdf_download',
    'menu_pdf_download_ranking',
    'rule_pdf_download_admin',
    'rule_pdf_download_ranking_admin',
    'access_pdf_download_admin',
    'access_pdf_download_ranking_admin',
)
# Deletion order for duplicate carddecks_ai copies: menus reference
# actions, actions reference search views.
DELETE_ORDER = (
    'ir.ui.menu',
    'ir.actions.act_window',
    'ir.ui.view',
    'ir.rule',
    'ir.model.access',
)


def _reassign_xmlids(cr):
    cr.execute("""
        UPDATE ir_model_data imd
        SET module = %s, noupdate = FALSE
        WHERE imd.module = %s
          AND imd.name IN %s
          AND NOT EXISTS (
              SELECT 1 FROM ir_model_data other
              WHERE other.module = %s AND other.name = imd.name)
        RETURNING imd.name
    """, (NEW_MODULE, OLD_MODULE, XMLIDS, NEW_MODULE))
    moved = sorted(row[0] for row in cr.fetchall())
    if moved:
        _logger.info(
            'carddecks_ai %s migration: reassigned %s record(s) to '
            'carddecks_print: %s.',
            SWAP_VERSION, len(moved), ', '.join(moved))
    return moved


def _delete_duplicates(cr):
    """Remove carddecks_ai copies where a carddecks_print copy of
    the same xmlid already exists (print installed before this
    upgrade, alongside the old PDF code in carddecks_ai)."""
    cr.execute("""
        SELECT imd.name, imd.model, imd.res_id, other.res_id
        FROM ir_model_data imd
        JOIN ir_model_data other
          ON other.module = %s AND other.name = imd.name
        WHERE imd.module = %s AND imd.name IN %s
    """, (NEW_MODULE, OLD_MODULE, XMLIDS))
    rows = cr.fetchall()
    if not rows:
        return
    # Same record under both xmlids: only the stale xmlid row goes.
    same = [row[0] for row in rows if row[2] == row[3]]
    if same:
        cr.execute("""
            DELETE FROM ir_model_data
            WHERE module = %s AND name IN %s
        """, (OLD_MODULE, tuple(same)))
        _logger.info(
            'carddecks_ai %s migration: dropped duplicate xmlid '
            'row(s) pointing at the carddecks_print record: %s.',
            SWAP_VERSION, ', '.join(sorted(same)))
    by_model = {}
    for name, model, res_id, other_res_id in rows:
        if res_id != other_res_id:
            by_model.setdefault(model, []).append((name, res_id))
    if not by_model:
        return
    from odoo import SUPERUSER_ID, api
    env = api.Environment(cr, SUPERUSER_ID, {})
    for model in DELETE_ORDER:
        entries = by_model.pop(model, [])
        if not entries:
            continue
        records = env[model].browse(
            [res_id for _name, res_id in entries]).exists()
        records.unlink()
        _logger.info(
            'carddecks_ai %s migration: deleted duplicate '
            'carddecks_ai %s record(s): %s.',
            SWAP_VERSION, model,
            ', '.join(sorted(name for name, _res_id in entries)))
    if by_model:  # unexpected model: fail loudly, do not guess
        raise RuntimeError(
            'carddecks_ai %s migration: duplicate xmlids of '
            'unexpected model(s) %s; refusing to delete.'
            % (SWAP_VERSION, ', '.join(sorted(by_model))))


def _clean_view_arch(cr):
    cr.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_name = 'ir_ui_view' AND column_name = 'arch_db'
    """)
    if not cr.fetchone():
        return
    cr.execute("""
        SELECT imd.name, v.id, v.arch_db::text
        FROM ir_model_data imd
        JOIN ir_ui_view v ON v.id = imd.res_id
        WHERE imd.module = %s AND imd.model = 'ir.ui.view'
          AND imd.name IN %s
          AND jsonb_typeof(v.arch_db) = 'object'
          AND (SELECT count(*) FROM jsonb_object_keys(v.arch_db)) > 1
    """, (NEW_MODULE, VIEW_XMLIDS))
    rows = cr.fetchall()
    if not rows:
        return
    cr.execute("""
        CREATE TABLE IF NOT EXISTS %s (
            id SERIAL PRIMARY KEY,
            module VARCHAR NOT NULL,
            xmlid VARCHAR NOT NULL,
            res_id INTEGER NOT NULL,
            migration_version VARCHAR NOT NULL,
            arch TEXT,
            backed_up_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """ % BACKUP_TABLE)
    for name, res_id, arch in rows:
        cr.execute("""
            INSERT INTO %s (module, xmlid, res_id, migration_version, arch)
            SELECT %%s, %%s, %%s, %%s, %%s
            WHERE NOT EXISTS (
                SELECT 1 FROM %s backup
                WHERE backup.module = %%s AND backup.xmlid = %%s
                  AND backup.res_id = %%s
                  AND backup.migration_version = %%s)
        """ % (BACKUP_TABLE, BACKUP_TABLE),
            (NEW_MODULE, name, res_id, SWAP_VERSION, arch,
             NEW_MODULE, name, res_id, SWAP_VERSION))
    cr.execute("""
        UPDATE ir_ui_view v
        SET arch_db = CASE WHEN v.arch_db ? 'en_US'
                           THEN jsonb_build_object(
                               'en_US', v.arch_db->'en_US')
                           ELSE '{}'::jsonb END
        FROM ir_model_data imd
        WHERE imd.res_id = v.id AND imd.module = %s
          AND imd.model = 'ir.ui.view' AND imd.name IN %s
          AND jsonb_typeof(v.arch_db) = 'object'
          AND (SELECT count(*) FROM jsonb_object_keys(v.arch_db)) > 1
    """, (NEW_MODULE, VIEW_XMLIDS))
    _logger.info(
        'carddecks_ai %s migration: backed up and dropped stale '
        'translated arch for %s view(s): %s.',
        SWAP_VERSION, len(rows),
        ', '.join(sorted(row[0] for row in rows)))


def migrate(cr, version):
    if not version:
        return
    _reassign_xmlids(cr)
    _delete_duplicates(cr)
    _clean_view_arch(cr)
