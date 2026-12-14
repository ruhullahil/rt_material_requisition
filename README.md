# Material Requisition Request

Odoo 19.0 Community addon for the retail stock replenishment task.

Store staff create a request for stock (from a warehouse location to a store
location), a manager approves it and an internal transfer gets created in
Inventory. The transfer is only confirmed, not validated, so the warehouse
team still handles it as usual.

Depends only on `stock`. No core changes.

## Install

1. Add the `rt_material_requisition` folder to `addons_path`.
2. Update the apps list and install "Material Requisition Request", or:

   ```
   ./odoo-bin -c odoo.conf -d <db> -i material_requisition_request
   ```

3. Turn on Storage Locations (Inventory > Configuration > Settings), otherwise
   you can't create the store locations.

## Groups

- User: create, edit and delete draft requests
- Approver: same as User + approve

I made separate groups instead of using Inventory Administrator for approval,
since approving store requests and administering Inventory are different
roles. The group is checked in `action_approve` too, not only on the button.

## Features

- Material requisition with company, source and destination location,
  requisition date and product lines (product, quantity, unit)
- Reason tab to explain why the stock is needed
- Draft / Approved status, approval only by the Approver group
- On approval, an internal transfer is created and confirmed (not validated)
- Transfers smart button showing the transfer and its backorders
- Delivered and Pending quantity on each line
- Delivered quantity can't go over the requested quantity, backorders included
- Can't save without product lines or with the same source and destination
- Approved requisitions and their lines are read-only and can't be deleted
- Chatter log for header changes, lines added/changed/removed (old and new
  values), the created transfer and backorders
- Own app in the main menu: Dashboard, and Operations with Material
  Requisitions and Transfers (only transfers created from a requisition)
- Dashboard with counts for
  draft, approved, not delivered, partially delivered, fully delivered and my
  requisitions. Approvers also get a list of requests waiting for approval,
  staff see their own drafts there. Every card opens the matching list
- Delivery status on each approved requisition, with filters and group by
- Multi-company record rules

## Approval

`action_approve` checks:

- user is in the Approver group
- at least one line, all quantities > 0
- both locations are internal and belong to the request's company
- source != destination

Then it creates one internal transfer (one move per line, same product, qty,
unit and locations), confirms it and sets the request to Approved. The rows
are locked first and already approved requests are skipped, so approving
twice won't create a second transfer.

`state` and the approval fields can't be written directly (e.g. over RPC),
only through the button.

## Transfer and backorders

Each move has `requisition_line_id`. On the line there is a stored Delivered
qty (done moves, converted to the line's unit) and a Pending qty (open moves).

A constraint on Delivered blocks delivering more than requested, counting the
transfer and its backorders together. It also blocks moves with a different
product than the line.

Backorder moves keep the line link, so the Transfers button on the request
shows the original transfer and its backorders (form if one, list if more).
Moves from two lines with the same product are not merged, otherwise the
quantities would get mixed up.

## Multi-company

Global record rules on both models (`company_id in company_ids`), plus
`check_company` on the relational fields, so users only see requests of their
allowed companies and can't mix in another company's locations or products.

## Testing the flow

1. As staff: Material Requisition > Operations > Material
   Requisitions, create
   WH/Stock -> WH/Store B with Rice 20 and Milk 50. No Approve button here.
2. Try saving with no lines or with the same location on both sides, you
   should get an error.
3. As approver: open the request and approve. It stays on the request, now
   Approved and read-only.
4. Open the transfer from the Transfers button. Source document is the
   request number, quantities match, state is Waiting/Ready.
5. Set Rice to 25 and validate, it's refused. Set it to 10, validate with a
   backorder. The line shows Delivered 10 / Pending 10 and the request now
   has 2 transfers.
6. Switch to the other company only, the requests of the first one are not
   visible anymore.

## Known limitations

- no stock availability check
- no inter-company transfers
- no cancel / reset to draft; if the transfer is cancelled the request stays
  Approved
- the quantity limit applies when validating, not while editing the demand
- moves added manually to the transfer aren't linked to a line, and returns
  aren't checked
- Inventory admins without a requisition group don't see the requests
- no automated tests (not required for the task)
