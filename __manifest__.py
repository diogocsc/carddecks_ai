{
    'name': 'Card Decks AI',
    'version': '16.0.1.4.0',
    'external_dependencies': {'python': ['reportlab']},
    'summary': 'AI generation of decks, cards and card images for premium users',
    'category': 'Website',
    'depends': ['carddecks', 'carddecks_game_premium', 'subscription_plans'],
    'data': [
        'security/ir.model.access.csv',
        'security/rules.xml',
        'views/ai_views.xml',
        'views/ai_templates.xml',
        'views/res_config_settings_views.xml',
        'views/ai_entry_templates.xml',
        'data/ai_cron.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
