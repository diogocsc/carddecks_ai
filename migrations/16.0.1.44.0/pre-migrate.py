# -*- coding: utf-8 -*-
"""Credits moved to carddecks_marketplace (16.0.1.23.0).

carddecks_ai now depends on carddecks_marketplace, so marketplace
upgrades first and adopts the credit xmlids (its pre-migrate).
This is the idempotent safety net: reassign any carddecks_ai credit
records marketplace has not adopted yet, and delete duplicates
where a marketplace copy already exists (menus, actions, views,
cron, rules, ACLs in that order). Balances/moves live in the
unchanged carddecks.ai.credit.* tables and are never touched.
"""
import logging
_logger = logging.getLogger(__name__)
XMLIDS = (
    'credits_page', 'view_ai_credit_account_tree',
    'action_ai_credit_account', 'menu_ai_credit_account',
    'cron_monthly_allowance',
    'rule_ai_credit_account_own', 'rule_ai_credit_account_admin',
    'rule_ai_credit_move_own', 'rule_ai_credit_move_admin',
    'access_ai_credit_account_user', 'access_ai_credit_move_user',
    'access_ai_credit_account_admin', 'access_ai_credit_move_admin',
)
DELETE_ORDER = ('ir.ui.menu', 'ir.actions.act_window', 'ir.ui.view',
                'ir.cron', 'ir.rule', 'ir.model.access')

def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ir_model_data imd SET module='carddecks_marketplace',
               noupdate=FALSE
        WHERE imd.module='carddecks_ai' AND imd.name IN %s
          AND NOT EXISTS (SELECT 1 FROM ir_model_data other
                          WHERE other.module='carddecks_marketplace'
                            AND other.name=imd.name)
        RETURNING imd.name
    """, (XMLIDS,))
    moved = sorted(r[0] for r in cr.fetchall())
    if moved:
        _logger.info('carddecks_ai 16.0.1.44.0: reassigned credit '
                     'record(s) to carddecks_marketplace: %s',
                     ', '.join(moved))
    cr.execute("""
        SELECT imd.name, imd.model, imd.res_id, other.res_id
        FROM ir_model_data imd JOIN ir_model_data other
          ON other.module='carddecks_marketplace' AND other.name=imd.name
        WHERE imd.module='carddecks_ai' AND imd.name IN %s
    """, (XMLIDS,))
    rows = cr.fetchall()
    same = [r[0] for r in rows if r[2] == r[3]]
    if same:
        cr.execute("""DELETE FROM ir_model_data WHERE module='carddecks_ai'
                      AND name IN %s""", (tuple(same),))
    by_model = {}
    for name, model, res_id, other_id in rows:
        if res_id != other_id:
            by_model.setdefault(model, []).append(res_id)
    if not by_model:
        return
    from odoo import SUPERUSER_ID, api
    env = api.Environment(cr, SUPERUSER_ID, {})
    for model in DELETE_ORDER:
        ids = by_model.pop(model, [])
        if ids:
            env[model].browse(ids).exists().unlink()
    if by_model:
        raise RuntimeError('carddecks_ai 16.0.1.44.0: duplicate credit '
                           'xmlids of unexpected model(s) %s' % sorted(by_model))
