from odoo import fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    requisition_line_id = fields.Many2one(
        'material.requisition.line', string="Requisition Line",
        index='btree_not_null', copy=False, readonly=True)

    def _prepare_move_split_vals(self, qty):
        vals = super()._prepare_move_split_vals(qty)
        vals['requisition_line_id'] = self.requisition_line_id.id
        return vals

    def _prepare_merge_moves_distinct_fields(self):
        return super()._prepare_merge_moves_distinct_fields() + ['requisition_line_id']
