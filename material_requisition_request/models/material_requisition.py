from markupsafe import Markup

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

APPROVAL_FIELDS = {'state', 'picking_id', 'approved_by_id', 'approved_date'}


class MaterialRequisition(models.Model):
    _name = 'material.requisition'
    _description = "Material Requisition"
    _inherit = ['mail.thread']
    _order = 'id desc'
    _check_company_auto = True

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
    requisition_date = fields.Date(
        string="Requisition Date", required=True, tracking=True, copy=False,
        default=fields.Date.context_today)
    reason = fields.Text(tracking=True)
    line_ids = fields.One2many('material.requisition.line', 'requisition_id', string="Products", copy=True)
    state = fields.Selection(
        [('draft', "Draft"), ('approved', "Approved")],
        default='draft', required=True, readonly=True, copy=False, tracking=True)
    picking_id = fields.Many2one(
        'stock.picking', string="Transfer", readonly=True, copy=False, check_company=True, tracking=True)
    picking_count = fields.Integer(string="Transfers", compute='_compute_picking_count', store=True)
    delivery_status = fields.Selection(
        [('pending', "Not Delivered"), ('partial', "Partially Delivered"), ('done', "Fully Delivered")],
        compute='_compute_delivery_status', store=True)
    approved_by_id = fields.Many2one('res.users', string="Approved By", readonly=True, copy=False)
    approved_date = fields.Datetime(readonly=True, copy=False)

    @api.depends('line_ids.move_ids.picking_id')
    def _compute_picking_count(self):
        for requisition in self:
            requisition.picking_count = len(requisition.line_ids.move_ids.picking_id)

    @api.depends('state', 'line_ids.quantity', 'line_ids.qty_delivered')
    def _compute_delivery_status(self):
        for requisition in self:
            lines = requisition.line_ids
            if requisition.state != 'approved':
                requisition.delivery_status = False
            elif all(line.uom_id.compare(line.qty_delivered, line.quantity) >= 0 for line in lines):
                requisition.delivery_status = 'done'
            elif any(line.qty_delivered for line in lines):
                requisition.delivery_status = 'partial'
            else:
                requisition.delivery_status = 'pending'

    @api.model
    def get_dashboard_data(self):
        is_approver = self.env.user.has_group('material_requisition_request.group_material_requisition_manager')
        domains = {
            'draft': [('state', '=', 'draft')],
            'approved': [('state', '=', 'approved')],
            'pending': [('delivery_status', '=', 'pending')],
            'partial': [('delivery_status', '=', 'partial')],
            'done': [('delivery_status', '=', 'done')],
            'mine': [('create_uid', '=', self.env.uid)],
        }
        counts = {key: self.search_count(domain) for key, domain in domains.items()}
        waiting_domain = domains['draft'] if is_approver else domains['draft'] + domains['mine']
        waiting = self.search_read(
            waiting_domain,
            ['name', 'requisition_date', 'location_id', 'location_dest_id', 'create_uid', 'company_id'],
            order='requisition_date asc, id asc', limit=20)
        return {
            'is_approver': is_approver,
            'counts': counts,
            'domains': domains,
            'waiting': waiting,
            'waiting_domain': waiting_domain,
        }

    @api.constrains('location_id', 'location_dest_id')
    def _check_locations_different(self):
        for requisition in self:
            if requisition.location_id == requisition.location_dest_id:
                raise ValidationError(self.env._("The source and destination locations must be different."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for field in APPROVAL_FIELDS:
                vals.pop(field, None)
            if vals.get('name', 'New') == 'New':
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('material.requisition') or 'New'
        requisitions = super(MaterialRequisition, self.with_context(skip_line_log=True)).create(vals_list)
        requisitions._check_has_lines()
        return requisitions.with_context(skip_line_log=False)

    def write(self, vals):
        if APPROVAL_FIELDS & vals.keys():
            raise UserError(self.env._("The status and the transfer are set by the Approve button only."))
        if any(r.state == 'approved' for r in self) and vals.keys() - {'message_main_attachment_id'}:
            raise UserError(self.env._("An approved requisition cannot be modified."))
        res = super().write(vals)
        if 'line_ids' in vals:
            self._check_has_lines()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_approved(self):
        if any(r.state == 'approved' for r in self):
            raise UserError(self.env._("An approved requisition cannot be deleted."))

    def _check_has_lines(self):
        for requisition in self:
            if not requisition.line_ids:
                raise ValidationError(self.env._("Add at least one product to the requisition."))

    def action_approve(self):
        if not self.env.user.has_group('material_requisition_request.group_material_requisition_manager'):
            raise AccessError(self.env._("Only material requisition approvers can approve requests."))
        self.lock_for_update()
        self.invalidate_recordset(['state', 'picking_id'])
        for requisition in self.filtered(lambda r: r.state == 'draft' and not r.picking_id):
            requisition._check_before_approve()
            picking = requisition._create_picking()
            super(MaterialRequisition, requisition).write({
                'state': 'approved',
                'picking_id': picking.id,
                'approved_by_id': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
            requisition.message_post(
                body=Markup("%s %s") % (self.env._("Approved. Transfer created:"), picking._get_html_link()),
                subtype_xmlid='mail.mt_note')
        return True

    def action_view_picking(self):
        self.ensure_one()
        pickings = self.line_ids.move_ids.picking_id
        if not pickings:
            return False
        action = {
            'type': 'ir.actions.act_window',
            'name': self.env._("Transfers"),
            'res_model': 'stock.picking',
        }
        if len(pickings) == 1:
            action.update(res_id=pickings.id, view_mode='form')
        else:
            action.update(domain=[('id', 'in', pickings.ids)], view_mode='list,form')
        return action

    def _check_before_approve(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError(self.env._("Add at least one product before approving %s.", self.name))
        if any(line.quantity <= 0 for line in self.line_ids):
            raise UserError(self.env._("All quantities on %s must be positive.", self.name))
        if self.location_id == self.location_dest_id:
            raise UserError(self.env._("The source and destination locations must be different."))
        for location in self.location_id | self.location_dest_id:
            if location.usage != 'internal':
                raise UserError(self.env._("%s is not an internal location.", location.display_name))
            if location.company_id != self.company_id:
                raise UserError(self.env._(
                    "%(location)s does not belong to %(company)s.",
                    location=location.display_name, company=self.company_id.name))

    def _get_picking_type(self):
        picking_type = self.location_id.warehouse_id.int_type_id or self.env['stock.picking.type'].search([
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
        picking.action_confirm()
        return picking
