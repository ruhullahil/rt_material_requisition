from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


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
    qty_delivered = fields.Float(
        string="Delivered", compute='_compute_qty_delivered', store=True, digits='Product Unit')
    qty_pending = fields.Float(string="Pending", compute='_compute_qty_pending', digits='Product Unit')

    _quantity_positive = models.Constraint('CHECK (quantity > 0)', "The quantity must be positive.")

    @api.depends('product_id')
    def _compute_uom_id(self):
        for line in self:
            line.uom_id = line.product_id.uom_id

    @api.depends('move_ids.state', 'move_ids.quantity', 'move_ids.product_uom', 'move_ids.product_id')
    def _compute_qty_delivered(self):
        for line in self:
            done_moves = line.move_ids.filtered(lambda m: m.state == 'done')
            line.qty_delivered = sum(
                move.product_uom._compute_quantity(move.quantity, line.uom_id, round=False)
                for move in done_moves
            )

    @api.depends('move_ids.state', 'move_ids.product_uom_qty', 'move_ids.product_uom')
    def _compute_qty_pending(self):
        for line in self:
            open_moves = line.move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
            line.qty_pending = sum(
                move.product_uom._compute_quantity(move.product_uom_qty, line.uom_id, round=False)
                for move in open_moves
            )

    @api.constrains('qty_delivered')
    def _check_qty_delivered(self):
        for line in self:
            if line.move_ids.product_id - line.product_id:
                raise ValidationError(self.env._(
                    "The transfer of %(requisition)s can only move %(product)s.",
                    requisition=line.requisition_id.name, product=line.product_id.display_name))
            if line.uom_id.compare(line.qty_delivered, line.quantity) > 0:
                raise ValidationError(self.env._(
                    "%(requisition)s requests %(qty)s %(uom)s of %(product)s; "
                    "you cannot deliver more (%(delivered)s %(uom)s).",
                    requisition=line.requisition_id.name, qty=line.quantity, uom=line.uom_id.name,
                    product=line.product_id.display_name, delivered=line.qty_delivered))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_requisition_draft()
        if not self.env.context.get('skip_line_log'):
            for line in lines:
                line._post_log(self.env._("Product added: %s", line._description_for_log()))
        return lines

    def write(self, vals):
        self._check_requisition_draft()
        old_values = {line.id: (line.product_id, line.quantity, line.uom_id) for line in self}
        res = super().write(vals)
        if 'requisition_id' in vals:
            self._check_requisition_draft()
        self._log_line_changes(old_values)
        return res

    def _log_line_changes(self, old_values):
        for line in self:
            old_product, old_qty, old_uom = old_values[line.id]
            changes = []
            if old_product != line.product_id:
                changes.append(f"{self.env._('Product')}: {old_product.display_name} -> {line.product_id.display_name}")
            if old_qty != line.quantity:
                changes.append(f"{self.env._('Quantity')}: {old_qty} -> {line.quantity}")
            if old_uom != line.uom_id:
                changes.append(f"{self.env._('Unit')}: {old_uom.name} -> {line.uom_id.name}")
            if changes:
                line._post_log(self.env._(
                    "Product line %(product)s changed: %(changes)s",
                    product=old_product.display_name, changes="; ".join(changes)))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_approved(self):
        self._check_requisition_draft()

    def unlink(self):
        logs = [(line.requisition_id, self.env._("Product removed: %s", line._description_for_log())) for line in self]
        res = super().unlink()
        for requisition, message in logs:
            if requisition.exists():
                requisition.message_post(body=message, subtype_xmlid='mail.mt_note')
        return res

    def _description_for_log(self):
        return f"{self.product_id.display_name} x {self.quantity} {self.uom_id.name}"

    def _post_log(self, message):
        self.requisition_id.message_post(body=message, subtype_xmlid='mail.mt_note')

    def _check_requisition_draft(self):
        if any(r.state != 'draft' for r in self.requisition_id):
            raise UserError(self.env._("Products of an approved requisition cannot be changed."))
