from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError

# Context marker set only by _action_approve. It is a Python object, so it
# cannot be forged through RPC, where the context is plain JSON.
_APPROVAL_TOKEN = object()


class MaterialRequisition(models.Model):
    _name = 'material.requisition'
    _description = "Material Requisition"
    _inherit = ['mail.thread']
    _order = 'id desc'
    _check_company_auto = True

    # Fields that only the approval step may set.
    _APPROVAL_FIELDS = {'state', 'picking_id', 'approved_by_id', 'approved_date'}

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default='New')
    company_id = fields.Many2one(
        'res.company', required=True, index=True, tracking=True,
        default=lambda self: self.env.company)
    location_id = fields.Many2one(
        'stock.location', string="Source Location", required=True, tracking=True, check_company=True,
        domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]")
    location_dest_id = fields.Many2one(
        'stock.location', string="Destination Location", required=True, tracking=True, check_company=True,
        domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]")
    line_ids = fields.One2many('material.requisition.line', 'requisition_id', string="Products", copy=True)
    state = fields.Selection(
        [('draft', "Draft"), ('approved', "Approved")],
        default='draft', required=True, readonly=True, copy=False, tracking=True)
    picking_id = fields.Many2one('stock.picking', string="Transfer", readonly=True, copy=False, check_company=True)
    approved_by_id = fields.Many2one('res.users', string="Approved By", readonly=True, copy=False)
    approved_date = fields.Datetime(readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        if any(
            vals.get('state', 'draft') != 'draft' or any(vals.get(f) for f in self._APPROVAL_FIELDS - {'state'})
            for vals in vals_list
        ):
            raise UserError(self.env._("A requisition is always created as a draft. Use the Approve button."))
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('material.requisition') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        if self.env.context.get('material_requisition_approval') is not _APPROVAL_TOKEN:
            if self._APPROVAL_FIELDS & vals.keys():
                raise UserError(self.env._("The status and the transfer are set by the Approve button only."))
            if self.filtered(lambda r: r.state == 'approved') and vals.keys() - self._get_editable_fields_after_approval():
                raise UserError(self.env._("An approved requisition cannot be modified."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_approved(self):
        if self.filtered(lambda r: r.state == 'approved'):
            raise UserError(self.env._("An approved requisition cannot be deleted."))

    def action_approve(self):
        if not self.env.user.has_group('material_requisition_request.group_material_requisition_manager'):
            raise AccessError(self.env._("Only material requisition approvers can approve requests."))
        # Lock the rows and re-read them, so a double click or a second user
        # approving at the same time cannot create a second transfer.
        self.lock_for_update()
        self.invalidate_recordset(['state', 'picking_id'])
        for requisition in self.filtered(lambda r: r.state == 'draft' and not r.picking_id):
            requisition._check_approvable()
            picking = requisition._create_picking()
            requisition.with_context(material_requisition_approval=_APPROVAL_TOKEN).write({
                'state': 'approved',
                'picking_id': picking.id,
                'approved_by_id': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
        if len(self) == 1:
            return self.action_view_picking()
        return True

    def action_view_picking(self):
        self.ensure_one()
        if not self.picking_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'res_id': self.picking_id.id,
            'view_mode': 'form',
        }

    def _get_editable_fields_after_approval(self):
        """Fields that may still change on an approved requisition: chatter
        bookkeeping written by mail.thread, never business data."""
        return {'message_main_attachment_id'}

    def _check_approvable(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError(self.env._("Add at least one product before approving %s.", self.name))
        if any(line.quantity <= 0 for line in self.line_ids):
            raise UserError(self.env._("All quantities on %s must be positive.", self.name))
        for location in self.location_id | self.location_dest_id:
            if location.usage != 'internal':
                raise UserError(self.env._("%s is not an internal location.", location.display_name))
            if location.company_id != self.company_id:
                raise UserError(self.env._(
                    "%(location)s does not belong to %(company)s.",
                    location=location.display_name, company=self.company_id.name))
        if self.location_id == self.location_dest_id:
            raise UserError(self.env._("The source and destination locations must be different."))

    def _get_picking_type(self):
        self.ensure_one()
        picking_type = self.location_id.warehouse_id.int_type_id
        if not picking_type:
            picking_type = self.env['stock.picking.type'].search([
                ('code', '=', 'internal'),
                ('company_id', '=', self.company_id.id),
            ], limit=1)
        if not picking_type:
            raise UserError(self.env._("No internal operation type exists for %s.", self.company_id.name))
        return picking_type

    def _create_picking(self):
        self.ensure_one()
        picking = self.env['stock.picking'].with_company(self.company_id).create({
            'picking_type_id': self._get_picking_type().id,
            'company_id': self.company_id.id,
            'location_id': self.location_id.id,
            'location_dest_id': self.location_dest_id.id,
            'origin': self.name,
            'move_ids': [Command.create({
                'product_id': line.product_id.id,
                'product_uom_qty': line.quantity,
                'product_uom': line.uom_id.id,
                'requisition_line_id': line.id,
                'location_id': self.location_id.id,
                'location_dest_id': self.location_dest_id.id,
                'company_id': self.company_id.id,
            }) for line in self.line_ids],
        })
        # Confirm only: the transfer is left Waiting/Ready, never validated.
        picking.action_confirm()
        return picking
