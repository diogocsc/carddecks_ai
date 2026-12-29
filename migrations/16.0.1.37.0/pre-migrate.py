# -*- coding: utf-8 -*-
"""Let updated carddecks_ai templates reach existing databases.

The module XML does not declare noupdate for any view, but a database may
nevertheless have ir_model_data.noupdate=true for some of them (for example
after manual data manipulation in the backend).  When that happens, module
upgrades silently keep the old arch: the PDF icon template kept rendering
an old version in staging even though the new static icon file was served.

Only carddecks_ai's own ir.ui.view records listed below are touched.  For
each one marked noupdate, its current arch is first copied to a small
backup table so any unknown local customization remains recoverable, then
noupdate is cleared so the normal module data load can install the new
arch during this upgrade.
"""

import logging

_logger = logging.getLogger(__name__)

XMLID_MODULE = 'carddecks_ai'
MIGRATION_VERSION = '16.0.1.37.0'
BACKUP_TABLE = 'carddecks_ai_view_arch_backup'

# Every template owned by this module: inherited entry-point/badge/audio/
# PDF-button views (changed recently) and the standalone pages.  If any of
# them is stuck on noupdate in the database, its arch never updates.
VIEW_XMLIDS = (
    'deck_list_print_pdf_button',
    'deck_detail_print_pdf_button',
    'my_decks_print_pdf_button',
    'deck_list_audio_button',
    'deck_detail_audio_button',
    'deck_card_audio_button',
    'my_decks_audio_button',
    'deck_list_ai_badge',
    'deck_detail_ai_badge',
    'deck_card_ai_badge',
    'edit_deck_ai_badge',
    'game_ai_badge',
    'ai_badge_card',
    'ai_badge_deck',
    'my_decks_ai_button',
    'create_deck_ai_button',
    'edit_deck_ai_more_cards',
    'edit_deck_ai_card_image',
    'deck_edit_pt',
    'my_decks_pt',
    'card_edit_pt',
    'generate_page',
    'credits_page',
    'audio_playlist_page',
)


def _arch_column(cr):
    cr.execute("""
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = 'ir_ui_view'
          AND column_name IN ('arch_db', 'arch')
        ORDER BY CASE column_name WHEN 'arch_db' THEN 0 ELSE 1 END
        LIMIT 1
    """)
    row = cr.fetchone()
    return row[0] if row else None


def migrate(cr, version):
    if not version:
        return

    cr.execute("""
        SELECT name, res_id
        FROM ir_model_data
        WHERE module = %s
          AND name IN %s
          AND model = 'ir.ui.view'
          AND COALESCE(noupdate, FALSE) = TRUE
    """, (XMLID_MODULE, VIEW_XMLIDS))
    rows = cr.fetchall()
    if not rows:
        _logger.info(
            'carddecks_ai noupdate migration: no carddecks_ai view is '
            'marked noupdate; nothing to do.')
        return

    arch_column = _arch_column(cr)
    if arch_column:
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
        for name, res_id in rows:
            cr.execute("""
                INSERT INTO %s
                    (module, xmlid, res_id, migration_version, arch)
                SELECT %%s, %%s, view.id, %%s, view.%s::TEXT
                FROM ir_ui_view view
                WHERE view.id = %%s
                  AND NOT EXISTS (
                      SELECT 1 FROM %s backup
                      WHERE backup.module = %%s
                        AND backup.xmlid = %%s
                        AND backup.res_id = view.id
                        AND backup.migration_version = %%s
                  )
            """ % (BACKUP_TABLE, arch_column, BACKUP_TABLE),
                (XMLID_MODULE, name, MIGRATION_VERSION, res_id,
                 XMLID_MODULE, name, MIGRATION_VERSION))
    else:
        _logger.warning(
            'carddecks_ai noupdate migration: no arch column found on '
            'ir_ui_view; clearing noupdate without an arch backup.')

    cr.execute("""
        UPDATE ir_model_data
        SET noupdate = FALSE
        WHERE module = %s
          AND name IN %s
          AND model = 'ir.ui.view'
          AND COALESCE(noupdate, FALSE) = TRUE
    """, (XMLID_MODULE, VIEW_XMLIDS))
    _logger.info(
        'carddecks_ai noupdate migration: backed up and cleared noupdate '
        'for %s view(s): %s.',
        len(rows), ', '.join(sorted(name for name, _res_id in rows)))
