# -*- coding: utf-8 -*-
"""Force AI credit/generation record rules + ACLs into the right shape.

Staging symptom (29 Dec 2026): after upgrading to 16.0.1.7.0 the admin
still only saw his own AI Credit Account, although security/rules.xml
(no noupdate) defines a base.group_system [(1, '=', 1)] bypass rule and
group rules are OR-ed in Odoo. That only happens if the rules in the DB
differ from the XML -- e.g. the "own only" rule exists as a GLOBAL rule
(no groups), which is AND-ed and no group bypass can widen it, or the
admin rule was never created. This migration rewrites both rules per
model, deactivates any other active global rule on these models, and
ensures the admin ACL lines exist. Idempotent.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

# model -> (own-rule xmlid, admin-rule xmlid, own domain)
RULES = {
    'carddecks.ai.credit.account': (
        'rule_ai_credit_account_own', 'rule_ai_credit_account_admin',
        "[('user_id', '=', user.id)]"),
    'carddecks.ai.credit.move': (
        'rule_ai_credit_move_own', 'rule_ai_credit_move_admin',
        "[('account_id.user_id', '=', user.id)]"),
    'carddecks.ai.generation': (
        'rule_ai_generation_own', 'rule_ai_generation_admin',
        "[('user_id', '=', user.id)]"),
}


def _ensure_rule(env, xmlid, model, domain, group):
    rule = env.ref('carddecks_ai.' + xmlid, raise_if_not_found=False)
    vals = {
        'name': '%s: %s' % (model.model, xmlid),
        'model_id': model.id,
        'domain_force': domain,
        'groups': [(6, 0, [group.id])],
        'perm_read': True, 'perm_write': True,
        'perm_create': True, 'perm_unlink': True,
        'active': True,
    }
    if rule:
        rule.write(vals)
    else:
        rule = env['ir.rule'].create(vals)
        env['ir.model.data'].create({
            'module': 'carddecks_ai', 'name': xmlid,
            'model': 'ir.rule', 'res_id': rule.id, 'noupdate': False,
        })
    _logger.info('AI rules migration: ensured %s (groups=%s, domain=%s)',
                 xmlid, group.name, domain)
    return rule


def _ensure_access(env, model, group, perms):
    access = env['ir.model.access'].search(
        [('model_id', '=', model.id), ('group_id', '=', group.id)], limit=1)
    vals = dict(perms, model_id=model.id, group_id=group.id,
                name='%s %s' % (model.model, group.name))
    if access:
        access.write(vals)
    else:
        env['ir.model.access'].create(vals)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    group_user = env.ref('base.group_user')
    group_system = env.ref('base.group_system')
    for model_name, (own_xmlid, admin_xmlid, own_domain) in RULES.items():
        model = env['ir.model'].search(
            [('model', '=', model_name)], limit=1)
        if not model:
            _logger.warning('AI rules migration: model %s missing',
                            model_name)
            continue
        own = _ensure_rule(env, own_xmlid, model, own_domain, group_user)
        admin = _ensure_rule(env, admin_xmlid, model, "[(1, '=', 1)]",
                             group_system)
        # A global (groupless) rule is AND-ed: it would cap the admin
        # bypass. Deactivate any other active global rule on the model.
        stray = env['ir.rule'].search([
            ('model_id', '=', model.id), ('groups', '=', False),
            ('active', '=', True), ('id', 'not in', (own.id, admin.id)),
        ])
        for rule in stray:
            _logger.warning(
                'AI rules migration: deactivating global rule %s (%s) '
                'on %s -- it blocked the admin bypass',
                rule.id, rule.name, model_name)
            rule.write({'active': False})
        _ensure_access(env, model, group_system, {
            'perm_read': True, 'perm_write': True,
            'perm_create': True, 'perm_unlink': True})
        _ensure_access(env, model, group_user, {
            'perm_read': True, 'perm_write': model_name.endswith('generation'),
            'perm_create': model_name.endswith('generation'),
            'perm_unlink': False})
    env['ir.rule'].clear_caches()
    _logger.info('AI rules migration done')
