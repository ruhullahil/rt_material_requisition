from odoo import api, fields, models
from odoo.exceptions import ValidationError


class StockMove(models.Model):
    _inherit = 'stock.move'

    # copy=False: a return or a duplicated transfer must not count against the
    # request. Backorders keep the link through _prepare_move_split_vals.
    requisition_line_id = fields.Many2one(
        'material.requisition.line', string="Requisition Line",
        index='btree_not_null', copy=False, readonly=True, check_company=True)

    @api.model_create_multi
    def create(self, vals_list):
        # A move added by hand to a requisition transfer is linked to the
        # requisition line of the same product, so the limits below apply to it.
        for vals in vals_list:
            if vals.get('requisition_line_id') or not vals.get('picking_id') or vals.get('origin_returned_move_id'):
                continue
            picking = self.env['stock.picking'].browse(vals['picking_id']).sudo()
            req_lines = picking.move_ids.requisition_line_id
            if req_lines:
                same_product = req_lines.filtered(lambda l: l.product_id.id == vals.get('product_id'))
                if not same_product:
                    raise ValidationError(self.env._(
                        "Transfer %s comes from a material requisition: only its requested products can be moved.",
                        picking.name))
                vals['requisition_line_id'] = same_product[0].id
        return super().create(vals_list)

    def _prepare_move_split_vals(self, qty):
        vals = super()._prepare_move_split_vals(qty)
        if self.requisition_line_id:
            vals['requisition_line_id'] = self.requisition_line_id.id
        return vals

    def _prepare_merge_moves_distinct_fields(self):
        # Never merge moves of two different requisition lines into one.
        return super()._prepare_merge_moves_distinct_fields() + ['requisition_line_id']

    @api.constrains('requisition_line_id', 'product_id', 'product_uom_qty', 'quantity', 'product_uom', 'state')
    def _check_requisition_line(self):
        self.requisition_line_id.sudo()._check_stock_moves()


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    @api.constrains('product_id', 'quantity', 'product_uom_id', 'move_id')
    def _check_requisition_line(self):
        self.move_id.requisition_line_id.sudo()._check_stock_moves()
