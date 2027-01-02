# -*- coding: utf-8 -*-
"""Re-home the monthly-allowance cron's server-action xmlid.

Credits (and their cron) moved to carddecks_marketplace in
carddecks_ai 16.0.1.44.0 / marketplace 16.0.1.23.0, and those
migrations adopted the ``cron_monthly_allowance`` xmlid. They missed
the implicit parent xmlid Odoo creates for the delegated
``ir.actions.server`` record: ``cron_monthly_allowance_ir_actions_server``
stayed owned by carddecks_ai while the ``ir.cron`` using that server
action is owned by carddecks_marketplace.

Odoo's ``ir.model.data._process_end`` only spares such a parent
record when the child (cron) xmlid was loaded in the same upgrade.
Upgrading carddecks_ai without carddecks_marketplace therefore tried
to delete the server action still referenced by ``ir_cron``
(``ir_cron_ir_actions_server_id_fkey``) and aborted the registry load.

This migration only changes ``ir_model_data`` ownership rows; it never
deletes the cron or the server-action record:
- parent xmlid only in carddecks_ai -> move it to
  carddecks_marketplace, the module that now defines the cron;
- same xmlid in both modules for the same record -> drop the
  carddecks_ai row;
- both modules but different records -> keep the xmlid that points at
  the server action actually used by the marketplace cron (or, failing
  that, the one still referenced by a cron) and drop only the other
  ownership row, preserving both records.
The cron xmlid adoption from 16.0.1.44.0 is repeated as a safety net.
Idempotent; fresh install is a no-op.
"""
import logging

_logger = logging.getLogger(__name__)

CRON_NAME = 'cron_monthly_allowance'
PARENT_NAME = 'cron_monthly_allowance_ir_actions_server'
OLD_MODULE = 'carddecks_ai'
NEW_MODULE = 'carddecks_marketplace'


def _imd(cr, module, name):
    cr.execute(
        "SELECT id, model, res_id FROM ir_model_data"
        " WHERE module = %s AND name = %s",
        (module, name))
    row = cr.fetchone()
    if not row:
        return None
    return {'id': row[0], 'model': row[1], 'res_id': row[2]}


def _move_imd(cr, imd_id):
    cr.execute(
        "UPDATE ir_model_data SET module = %s, noupdate = FALSE"
        " WHERE id = %s",
        (NEW_MODULE, imd_id))


def _delete_imd(cr, imd_id):
    cr.execute("DELETE FROM ir_model_data WHERE id = %s", (imd_id,))


def _adopt_cron_xmlid(cr):
    ai = _imd(cr, OLD_MODULE, CRON_NAME)
    if not ai:
        return
    if ai['model'] != 'ir.cron':
        _logger.warning(
            'carddecks_ai 16.0.1.51.0: dropping unexpected %s.%s xmlid'
            ' (model %s); record preserved',
            OLD_MODULE, CRON_NAME, ai['model'])
        _delete_imd(cr, ai['id'])
        return
    mkt = _imd(cr, NEW_MODULE, CRON_NAME)
    if not mkt:
        _move_imd(cr, ai['id'])
        _logger.info(
            'carddecks_ai 16.0.1.51.0: reassigned %s to %s',
            CRON_NAME, NEW_MODULE)
    else:
        # Same record: duplicate ownership row. Different records:
        # a duplicate cron pre-dating this fix; preserve both records
        # and only drop the stale ownership so _process_end cannot
        # delete a cron/server action still in use.
        _delete_imd(cr, ai['id'])
        _logger.info(
            'carddecks_ai 16.0.1.51.0: dropped stale %s.%s xmlid'
            ' (marketplace cron res_id=%s, carddecks_ai res_id=%s);'
            ' records preserved',
            OLD_MODULE, CRON_NAME, mkt['res_id'], ai['res_id'])


def _marketplace_cron_server_id(cr):
    cr.execute(
        "SELECT c.ir_actions_server_id FROM ir_model_data imd"
        " JOIN ir_cron c ON c.id = imd.res_id"
        " WHERE imd.module = %s AND imd.name = %s"
        " AND imd.model = 'ir.cron'",
        (NEW_MODULE, CRON_NAME))
    row = cr.fetchone()
    return row[0] if row else None


def _referenced_server_ids(cr, res_ids):
    res_ids = [res_id for res_id in res_ids if res_id]
    if not res_ids:
        return set()
    cr.execute(
        "SELECT DISTINCT ir_actions_server_id FROM ir_cron"
        " WHERE ir_actions_server_id IN %s",
        (tuple(res_ids),))
    return {row[0] for row in cr.fetchall()}


def migrate(cr, version):
    if not version:
        return
    _adopt_cron_xmlid(cr)

    ai = _imd(cr, OLD_MODULE, PARENT_NAME)
    if not ai:
        return
    if ai['model'] != 'ir.actions.server':
        _logger.warning(
            'carddecks_ai 16.0.1.51.0: dropping unexpected %s.%s xmlid'
            ' (model %s); record preserved',
            OLD_MODULE, PARENT_NAME, ai['model'])
        _delete_imd(cr, ai['id'])
        return

    mkt = _imd(cr, NEW_MODULE, PARENT_NAME)
    if not mkt:
        _move_imd(cr, ai['id'])
        _logger.info(
            'carddecks_ai 16.0.1.51.0: reassigned %s to %s',
            PARENT_NAME, NEW_MODULE)
        return

    if mkt['res_id'] == ai['res_id']:
        _delete_imd(cr, ai['id'])
        _logger.info(
            'carddecks_ai 16.0.1.51.0: dropped duplicate %s.%s xmlid'
            ' (same server action %s as %s)',
            OLD_MODULE, PARENT_NAME, ai['res_id'], NEW_MODULE)
        return

    desired = _marketplace_cron_server_id(cr)
    referenced = _referenced_server_ids(cr, [ai['res_id'], mkt['res_id']])
    keep_ai_record = (
        desired == ai['res_id']
        or (desired != mkt['res_id']
            and ai['res_id'] in referenced
            and mkt['res_id'] not in referenced))
    if keep_ai_record:
        _delete_imd(cr, mkt['id'])
        _move_imd(cr, ai['id'])
        _logger.info(
            'carddecks_ai 16.0.1.51.0: %s now owned by %s pointing at'
            ' server action %s used by the marketplace cron;'
            ' previous xmlid target %s preserved',
            PARENT_NAME, NEW_MODULE, ai['res_id'], mkt['res_id'])
    else:
        _delete_imd(cr, ai['id'])
        _logger.warning(
            'carddecks_ai 16.0.1.51.0: dropped stale %s.%s xmlid'
            ' (server action %s; marketplace xmlid points at %s,'
            ' marketplace cron uses %s); records preserved',
            OLD_MODULE, PARENT_NAME, ai['res_id'], mkt['res_id'], desired)
