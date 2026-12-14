{
    'name': 'Material Requisition Request',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'summary': "Store replenishment requests approved into internal transfers",
    'description': """
Store staff request stock from a warehouse location to a store location.
An authorized approver approves the request, which creates a linked internal
transfer in standard Odoo Inventory.
    """,
    'depends': ['stock'],
    'data': [
        'security/material_requisition_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'views/material_requisition_views.xml',
        'views/material_requisition_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'material_requisition_request/static/src/dashboard/*',
        ],
    },
    'application': True,
    'license': 'LGPL-3',
}
