from odoo import http
from odoo.http import request


class AiController(http.Controller):

    @http.route('/ai/generate', type='http', auth='user', website=True)
    def generate_page(self, **kwargs):
        account = request.env['carddecks.ai.credit.account'].get_or_create(request.env.user)
        return request.render('carddecks_ai.generate_page', {
            'balance': account.balance,
        })
