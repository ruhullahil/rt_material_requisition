from markupsafe import Markup

from odoo import models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _create_backorder(self, backorder_moves=None):
        backorders = super()._create_backorder(backorder_moves=backorder_moves)
        for backorder in backorders:
            requisition = backorder.move_ids.requisition_line_id.requisition_id[:1].sudo()
            if requisition:
                requisition.message_post(
                    body=Markup("%s %s") % (self.env._("Backorder created:"), backorder._get_html_link()),
                    subtype_xmlid='mail.mt_note')
        return backorders
