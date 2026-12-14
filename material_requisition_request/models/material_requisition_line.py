from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_round


class MaterialRequisitionLine(models.Model):
    _name = 'material.requisition.line'
    _description = "Material Requisition Line"
    _check_company_auto = True

    requisition_id = fields.Many2one('material.requisition', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='requisition_id.company_id', store=True, index=True)
    product_id = fields.Many2one(
        'product.product', required=True, check_company=True,
        domain="[('is_storable', '=', True)]")
    quantity = fields.Float(required=True, default=1.0, digits='Product Unit')
    uom_id = fields.Many2one(
        'uom.uom', string="Unit", required=True,
        compute='_compute_uom_id', store=True, readonly=False, precompute=True)

    move_ids = fields.One2many('stock.move', 'requisition_line_id', string="Stock Moves", readonly=True)
    qty_transferred = fields.Float(
        string="Transferred", compute='_compute_qty_transferred', digits='Product Unit',
        help="Quantity already moved by done stock moves, in the unit of this line.")

    _quantity_positive = models.Constraint('CHECK (quantity > 0)', "The quantity must be positive.")

    @api.depends('product_id')
    def _compute_uom_id(self):
        for line in self:
            line.uom_id = line.product_id.uom_id

    @api.depends('move_ids.state', 'move_ids.quantity', 'move_ids.product_uom')
    def _compute_qty_transferred(self):
        for line in self:
            line.qty_transferred = sum(
                move.product_uom._compute_quantity(move.quantity, line.uom_id, round=False)
                for move in line.move_ids.filtered(lambda m: m.state == 'done')
            )

    def _check_stock_moves(self):
        """The stock moves of a line (the transfer and its backorders) must
        move the requested product, and neither their demand nor the quantity
        in their detailed operations may exceed the requested quantity."""
        for line in self:
            moves = line.move_ids.filtered(lambda m: m.state != 'cancel')
            wrong_product = (moves.product_id | moves.move_line_ids.product_id) - line.product_id
            if wrong_product:
                raise ValidationError(self.env._(
                    "%(requisition)s requests %(product)s: its transfer cannot move %(other)s.",
                    requisition=line.requisition_id.name, product=line.product_id.display_name,
                    other=", ".join(wrong_product.mapped('display_name'))))
            rounding = line.uom_id.rounding
            demand = sum(m.product_uom._compute_quantity(m.product_uom_qty, line.uom_id, round=False) for m in moves)
            done = sum(
                ml.product_uom_id._compute_quantity(ml.quantity, line.uom_id, round=False)
                for ml in moves.move_line_ids
            )
            for label, qty in ((self.env._("demand"), demand), (self.env._("quantity"), done)):
                if float_compare(qty, line.quantity, precision_rounding=rounding) > 0:
                    raise ValidationError(self.env._(
                        "%(requisition)s requests %(qty)s %(uom)s of %(product)s: the transfer %(label)s "
                        "(%(move_qty)s %(uom)s) cannot be greater.",
                        requisition=line.requisition_id.name, qty=line.quantity, uom=line.uom_id.name,
                        product=line.product_id.display_name, label=label,
                        move_qty=float_round(qty, precision_rounding=rounding)))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_requisition_draft()
        return lines

    def write(self, vals):
        self._check_requisition_draft()
        res = super().write(vals)
        if 'requisition_id' in vals:
            self._check_requisition_draft()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_approved(self):
        self._check_requisition_draft()

    def _check_requisition_draft(self):
        if self.requisition_id.filtered(lambda r: r.state != 'draft'):
            raise UserError(self.env._("Products of an approved requisition cannot be changed."))
