{
    'name': 'Card Decks AI',
    'version': '16.0.1.52.0',
    'summary': 'AI generation of decks, cards and card images for premium users',
    'category': 'Website',
    # Print-shop PDF export moved to carddecks_print in
    # 16.0.1.42.0. Deliberately NO dependency on it (clean
    # architecture): install carddecks_print first, then upgrade
    # this module; migrations/16.0.1.42.0 removes the duplicated
    # PDF records this module used to own. See carddecks_print
    # README for the exact sequence.
    # carddecks_images: GitHub image storage/proxy (upload delegates
    # there; token/repo settings live there now).
    'depends': ['carddecks', 'carddecks_game_premium', 'subscription_plans',
                'carddecks_marketplace', 'carddecks_images'],
    'data': [
        'security/ir.model.access.csv',
        'security/rules.xml',
        'views/ai_views.xml',
        'views/ai_templates.xml',
        'views/res_config_settings_views.xml',
        'views/ai_entry_templates.xml',
        'views/ai_badge_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'carddecks_ai/static/src/css/ai_draw_popup.css',
            'carddecks_ai/static/src/js/ai_draw_popup.js',
        ],
    },
    'installable': True,
    'license': 'LGPL-3',
}
