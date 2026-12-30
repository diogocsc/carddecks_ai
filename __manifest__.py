{
    'name': 'Card Decks AI',
    'version': '16.0.1.42.0',
    'summary': 'AI generation of decks, cards and card images for premium users',
    'category': 'Website',
    # carddecks_print: print-shop PDF export moved there in
    # 16.0.1.42.0; depending on it makes a single upgrade of this
    # module install it and adopt the PDF records/log (see
    # migrations/16.0.1.42.0 and carddecks_print/hooks.py).
    'depends': ['carddecks', 'carddecks_game_premium',
                'subscription_plans', 'carddecks_print'],
    'data': [
        'security/ir.model.access.csv',
        'security/rules.xml',
        'views/ai_views.xml',
        'views/ai_templates.xml',
        'views/res_config_settings_views.xml',
        'views/ai_entry_templates.xml',
        'views/ai_badge_templates.xml',
        'data/ai_cron.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
