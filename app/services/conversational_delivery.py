from app.services.delivery_service import addresses, select_address
from app.services.cart_service import get_cart, get_checkout_snapshot
from app.services.checkout_validation_service import validate_payment_eligibility
from app.services.language_service import normalize_multilingual_command


def valid_cart(customer_id, pending):
    cart = get_cart(pending['cart_id'])
    if not cart or cart['customer_id'] != customer_id or cart['status'] != 'ACTIVE' or not cart['items'] or get_checkout_snapshot(cart) != pending.get('checkout_snapshot'):
        return None
    if validate_payment_eligibility(cart_id=cart['cart_id'], customer_id=customer_id)['payment_decision'] != 'PAYMENT_ALLOWED':
        return None
    return cart


def start_delivery(customer_id, pending):
    if not valid_cart(customer_id, pending):
        return None, 'Your cart or eligibility changed. Say checkout to review again.'
    rows = addresses(customer_id)
    if not rows:
        return {**pending, 'stage': 'DELIVERY_NEW'}, (
            'You have no saved delivery addresses. '
            'Please type or dictate your complete delivery address, '
            'including recipient, phone and PIN code. '
            'Say cancel to stop.'
        )
    options = '\n'.join(f"{i+1}. {r['label']}: {r['address']}" for i,r in enumerate(rows))
    return {**pending, 'stage':'DELIVERY_SELECT', 'delivery_options':rows}, 'Choose a delivery address:\n'+options+'\nReply with the option number, default, or new address. Say cancel to stop.'


def advance_delivery(customer_id, pending, message):
    stage = pending['stage']
    answer = normalize_multilingual_command(message, stage).casefold().strip().rstrip('.?!।')
    if answer in ('cancel','no','stop','checkout later'):
        return None, 'Checkout cancelled. Your cart is unchanged.', None
    cart = valid_cart(customer_id, pending)
    if not cart:
        return None, 'Your cart or eligibility changed. Say checkout to review again.', None
    if stage == 'DELIVERY_SELECT':
        if answer in ('new','new address'):
            return {**pending,'stage':'DELIVERY_NEW'}, 'Type or dictate your complete delivery address, including recipient, phone and PIN code. It will be used for this order only.', None
        rows = pending['delivery_options']
        words = {'one':1,'two':2,'three':3,'four':4,'five':5}
        if answer in ('default', 'existing address'):
            number = next(
                (i + 1 for i, row in enumerate(rows)
                 if row.get('is_default')),
                0
            )
            if not number and answer == 'existing address' and len(rows) == 1:
                number = 1
            if not number:
                return pending, 'No default address is set. Choose a listed address number.', None
        else:
            number = words.get(
                answer,
                int(answer) if answer.isascii() and answer.isdigit()
                and len(answer) < 5 else 0
            )
        if not 1 <= number <= len(rows):
            return pending, 'Reply with a listed address number or new address.', None
        chosen = rows[number-1]
        if not any(r['address_id']==chosen['address_id'] and r['address']==chosen['address'] for r in addresses(customer_id)):
            p, text = start_delivery(customer_id,pending); return p, 'Saved addresses changed. '+text, None
        address = chosen['address']; address_id=chosen['address_id']
    elif stage == 'DELIVERY_NEW':
        address=message.strip(); address_id=None
        if not 10 <= len(address) <= 500:
            return pending, 'Enter a complete address (10–500 characters), or cancel.', None
    else:
        if answer not in ('yes','confirm','confirm payment','pay now'):
            return pending, 'Reply yes to confirm the displayed delivery address and total, or cancel.', None
        address=pending['delivery_address']; address_id=pending['delivery_address_id']
        if address_id is not None and not any(r['address_id']==address_id and r['address']==address for r in addresses(customer_id)):
            return None, 'The saved address changed. Say checkout to review again.', None
        try:
            # Store the exact reviewed text, not a mutable address reference.
            select_address(cart['cart_id'],customer_id,None,address,'Other',False)
        except ValueError as error:
            return None,str(error),None
        return {**pending,'stage':'PAYMENT_READY'}, 'Delivery confirmed. Open secure payment to review the final details and authorize your test payment.', {'type':'INITIATE_PAYMENT','cart_id':cart['cart_id'],'delivery_confirmed':True}
    return {**pending,'stage':'DELIVERY_CONFIRM','delivery_address':address,'delivery_address_id':address_id}, f"Deliver to: {address}\nTotal: ₹{cart['total_amount']:.2f}\nConfirm delivery and proceed to secure payment? (yes/no)", None
