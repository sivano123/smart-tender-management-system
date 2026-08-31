∑„from datetime import datetime, timezone
from django.shortcuts import render, redirect,get_object_or_404
from django.contrib import messages
from .forms import *
from .models import *
from django.utils import timezone
from django.utils.timezone import now
from django.db.models import Sum, Q
from datetime import datetime

def adminhome(request):
    return render(request,'admin.html')
def deliveryhome(request):
    return render(request,'delivery.html')
def userhome(request):
    return render(request,'user.html')
def userhomenew(request):
    return render(request,'userdashboard.html')
def creatorhome(request):
    return render(request,'creator.html')
def creator_signup(request):
    if request.method == 'POST':
        form = creatorform(request.POST)
        loginformdata = loginform(request.POST)
        print(form,loginformdata)
        if form.is_valid() and loginformdata.is_valid():

            # save login data
            a = loginformdata.save(commit=False)
            a.usertype = "creator"
            a.save()

            # save user registration referencing login table
            b = form.save(commit=False)
            b.login_id = a
            b.save()

            messages.success(request, "Successfully registered")
            return redirect('signin')

    else:
        form = userform()
        loginformdata = loginform()

    return render(request, 'creatorssignup.html')

def signin(request):
    if request.method == 'POST':
        form = LoginForm(request.POST)
        print(form)
        if form.is_valid():
            email = form.cleaned_data['email']
            password = form.cleaned_data['password']
            print(email)
            print(password)
            try:
                user = login_table.objects.filter(email=email).first()

                if user.password == password:

                    if user.usertype == 'user':
                        request.session['userid'] = user.login_id
                        return redirect('userhomenew')

                    elif user.usertype == 'delivery':
                        request.session['userid'] = user.login_id
                        return redirect('deliveryhome')
                    elif user.usertype == 'creator' :
                        request.session['userid'] = user.login_id
                        return redirect('creatorhome')


                else:
                    messages.error(request, 'Invalid Password')

            except login_table.DoesNotExist:
                messages.error(request, 'User does not exist')

    else:
        form = LoginForm()

    return render(request, 'signin.html')
def user_signup(request):
    if request.method == 'POST':
        form = userform(request.POST)
        loginformdata = loginform(request.POST)
        print(form)
        print(loginformdata)
        if form.is_valid() and loginformdata.is_valid():

            # save login data
            a = loginformdata.save(commit=False)
            a.usertype = "user"
            a.save()

            # save user registration referencing login table
            b = form.save(commit=False)
            b.login_id = a
            b.save()

            messages.success(request, "Successfully registered")
            return redirect('user_signup')
    else:
        form = userform()
        loginformdata = loginform()
    return render(request,'userreg.html',{'form':form,'loginform':loginformdata})
def delivery_signup(request):
    if request.method == 'POST':
        form = deliveryform(request.POST)
        loginformdata = loginform(request.POST)   
        if form.is_valid() and loginformdata.is_valid():

            # save login data
            a = loginformdata.save(commit=False)
            a.usertype = "delivery"
            a.save()

            # save user registration referencing login table
            b = form.save(commit=False)
            b.login_id = a
            b.save()

            messages.success(request, "Successfully registered")
            return redirect('delivery_signup')
    else:
        form = deliveryform()
        loginformdata = loginform()
    return render(request,'deliveryreg.html',{'form':form,'loginform':loginformdata})


def userprofile(request):
    userid=request.session.get('userid')
    login_details=get_object_or_404(login_table,login_id=userid)
    data=get_object_or_404(customer_table,login_id=userid)

    if request.method=='POST':
        form=userform(request.POST,instance=data)
        form2=loginforms(request.POST,instance=login_details)


        if form.is_valid() and form2.is_valid():
            form.save()
            form2.save()
            return redirect('userhome')
    else:
        form=userform(instance=data)
        form2=loginforms(instance=login_details)

    return render(request,'userprofile.html',{'form':form,'form2':form2})
def creatorprofile(request):
    userid=request.session.get('userid')
    login_details=get_object_or_404(login_table,login_id=userid)
    data=get_object_or_404(creator_table,login_id=userid)

    if request.method=='POST':
        form=creatorform(request.POST,instance=data)
        form2=loginforms(request.POST,instance=login_details)


        if form.is_valid() and form2.is_valid():
            form.save()
            form2.save()
            return redirect('creatorhome')
    else:
        form=creatorform(instance=data)
        form2=loginforms(instance=login_details)

    return render(request,'creatorprofile.html',{'form':form,'form2':form2})
def deliveryprofile(request):
    userid=request.session.get('userid')
    login_details=get_object_or_404(login_table,login_id=userid)
    data=get_object_or_404(delivery_table,login_id=userid)

    if request.method=='POST':
        form=deliveryform(request.POST,instance=data)
        form2=loginforms(request.POST,instance=login_details)


        if form.is_valid() and form2.is_valid():
            form.save()
            form2.save()
            return redirect('deliveryhome')
    else:
        form=deliveryform(instance=data)
        form2=loginforms(instance=login_details)

    return render(request,'deliveryprofile.html',{'form':form,'form2':form2})


def add_product(request):
    login_id = request.session.get('userid')

    if not login_id:
        return redirect('signin')
    creator = get_object_or_404(creator_table, login_id=login_id)


    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        print(form)
        if form.is_valid():
            prod = form.save(commit=False)
            prod.creator_id = creator
            prod.save()
            return redirect('creatorhome')
    else:
        form = ProductForm()
    product = category_table.objects.all()
    return render(request, 'addproduct.html', {'form': form,'products':product})

def creator_products(request):
    login_id = request.session.get('userid')

    if not login_id:
        return redirect('signin')

    creator = creator_table.objects.get(login_id=login_id)
    products = product_table.objects.filter(creator_id=creator)

    return render(request, 'viewproduct_creator.html', {'products': products})
from django.shortcuts import render, get_object_or_404, redirect

def edit_product(request, id):
    product = get_object_or_404(product_table, product_id=id)

    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            form.save()
            return redirect('creatorhome')  # change to your page
        else:
            print(form.errors)  # DEBUG
    else:
        form = ProductForm(instance=product)

    return render(request, 'addproductedit.html', {'form': form})


def delete_product(request, id):
    product = get_object_or_404(product_table, product_id=id)
    product.delete()
    return redirect('productscreator')

from django.utils import timezone

def product_view_user(request):
    query = request.GET.get('q')
    if query:
        products = product_table.objects.filter(
            Q(product_name__icontains=query) | 
            Q(description__icontains=query) |
            Q(product_category__icontains=query),
            auction_category='auction'
        ).order_by('-product_id')
    else:
        products = product_table.objects.filter(auction_category='auction').order_by('-product_id')
    now = timezone.localtime(timezone.now())
    
    # helper to get customer safely
    customer = None
    if request.session.get('userid'):
        try:
            customer = customer_table.objects.get(login_id=request.session.get('userid'))
        except customer_table.DoesNotExist:
            pass

    product_data = []

    for product in products:
        start_datetime = timezone.make_aware(
            datetime.combine(product.auction_start_date, product.auction_start_time)
        )
        end_datetime = timezone.make_aware(
            datetime.combine(product.auction_end_date, product.auction_end_time)
        )

        # 1. Calculate Status
        if now < start_datetime:
            status = 'upcoming'
            status_display = "Starting Soon"
            join_allowed = False
            status_message = "Auction has not started yet."
        elif now > end_datetime:
            status = 'ended'
            status_display = "Auction Ended"
            join_allowed = False
            status_message = "Auction has ended."
        else:
            status = 'active'
            status_display = "Active"
            # Check if user joined only if active
            if customer:
                already_joined = auction_table.objects.filter(product_id=product, customer_id=customer).exists()
                if already_joined:
                    join_allowed = False # Or true if you want to allow them to go to bidding page directly? Usually 'False' for 'Join' button, but we might want a 'Bid Now' button.
                    # Let's keep logic simple: 'join_allowed' controls the "Submit a bid" button on card which usually forces a join first.
                    status_message = "You have already joined."
                else:
                    join_allowed = True
                    status_message = ""
            else:
                join_allowed = False
                status_message = "Please login to join."

        # 2. Get Current Bid
        # Find the auction entry for this product to link bids (assuming 1-1 mapping for simplicity or taking the latest)
        # Bids are linked to auction_id, which links to product_id.
        # So we need to find the auction_table entry for this product.
        # There might be multiple auction entries if re-listed? treating latest for now.
        
        # We need to find the specific auction instance to look up bids. 
        # But wait, auction_table seems to be a join table (User <-> Product). 
        # Let's check `bidding_page` logic: `bid_table` links to `auction_id` AND `product_id`.
        # `bid_table` has `product_id`. We can query `bid_table` directly by `product_id`.
        
        highest_bid_amount = bid_table.objects.filter(product_id=product).aggregate(Max('amount'))['amount__max']
        current_bid = highest_bid_amount if highest_bid_amount else product.amount

        product_data.append({
            'product': product,
            'status': status,
            'status_display': status_display,
            'join_allowed': join_allowed,
            'status_message': status_message,
            'current_bid': current_bid,
            'end_datetime': end_datetime,
        })

    # Separate featured (first 3 active or just first 3)
    featured_data = product_data[:3] 

    # Read messages from session and delete them after reading
    join_error = request.session.pop('join_error', '')
    join_success = request.session.pop('join_success', '')

    return render(request, 'newuserview.html', {
        'product_data': product_data,
        'featured_data': featured_data,
        'now': now,
        'join_error': join_error,
        'join_success': join_success
    })

from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponse
from django.utils import timezone
from datetime import datetime

def add_bid(request, product_id, amount):
    login_id = request.session.get('userid')

    if not login_id:
        return redirect('signin')

    user = get_object_or_404(customer_table, login_id=login_id)
    product = get_object_or_404(product_table, product_id=product_id)

    # Check auction start datetime
    start_datetime = timezone.make_aware(
        datetime.combine(product.auction_start_date, product.auction_start_time)
    )
    now = timezone.localtime(timezone.now())

    if now >= start_datetime:
        # Instead of redirecting to a separate page, show a message
        request.session['join_error'] = "Auction already started. You cannot join now."
        return redirect('product_view_user')

    # Check if user already joined
    joined = auction_table.objects.filter(product_id=product, customer_id=user).exists()
    if joined:
        request.session['join_error'] = "You have already joined this auction."
        return redirect('product_view_user')

    # Create join
    auction_table.objects.create(product_id=product, customer_id=user)
    request.session['join_success'] = "You have successfully joined this auction."
    return redirect('product_view_user')

from django.utils import timezone
from datetime import datetime
from django.utils import timezone
from datetime import datetime

def ongoing_bids(request):
    from datetime import timedelta
    
    now = timezone.now()
    upcoming_auctions = []
    live_auctions = []
    ended_auctions = []
    won_auctions = []

    auctions = auction_table.objects.select_related('product_id')

    for auction in auctions:
        product = auction.product_id

        if not all([
            product.auction_start_date,
            product.auction_start_time,
            product.auction_end_date,
            product.auction_end_time
        ]):
            continue

        start_dt = timezone.make_aware(
            datetime.combine(product.auction_start_date, product.auction_start_time)
        )
        end_dt = timezone.make_aware(
            datetime.combine(product.auction_end_date, product.auction_end_time)
        )

        auction_item = {
            'auction': auction,
            'product': product,
            'can_bid': start_dt <= now <= end_dt,
            'auction_ended': now > end_dt,
            'start_dt': start_dt,
            'end_dt': end_dt
        }

        # Categorize auctions
        if now < start_dt:
            upcoming_auctions.append(auction_item)
        elif start_dt <= now <= end_dt:
            live_auctions.append(auction_item)
        else:
            ended_auctions.append(auction_item)

    # Get won auctions for current user
    if request.user.is_authenticated:
        try:
            customer = customer_table.objects.get(login_id=request.user)
            
            # Get all ended auctions and check if user has highest bid
            for ended_item in ended_auctions:
                highest_bid = bid_table.objects.filter(
                    auction_id=ended_item['auction'].auction_id
                ).order_by('-amount').first()
                
                # Check if current user has the highest bid
                if highest_bid and highest_bid.login_id == customer:
                    payment_deadline = ended_item['end_dt'] + timedelta(days=1)
                    time_remaining = payment_deadline - now
                    payment_expired = now > payment_deadline
                    
                    # Get second highest bid for alternative
                    second_highest_bid = bid_table.objects.filter(
                        auction_id=ended_item['auction'].auction_id
                    ).order_by('-amount')[1:2].first()
                    
                    won_item = {
                        'auction': ended_item['auction'],
                        'product': ended_item['product'],
                        'winning_bid': highest_bid,
                        'payment_deadline': payment_deadline,
                        'time_remaining': time_remaining,
                        'payment_expired': payment_expired,
                        'second_highest_bid': second_highest_bid,
                        'end_dt': ended_item['end_dt']
                    }
                    won_auctions.append(won_item)
        except customer_table.DoesNotExist:
            pass

    return render(request, 'ongoing_bids.html', {
        'upcoming_auctions': upcoming_auctions,
        'live_auctions': live_auctions,
        'ended_auctions': ended_auctions,
        'won_auctions': won_auctions,
        'auction_data': live_auctions  # For backward compatibility
    })


def add_category(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            return redirect('add_category')
    else:
        form = CategoryForm()
    products = category_table.objects.all()

    return render(request, 'product_category.html', {'form': form,'products': products})

def category_view(request):
    return render(request, 'product_category.html', {})

def edit_category(request, id):
    category = get_object_or_404(category_table,product_category_id=id)

    if request.method == 'POST':
        form = CategoryForm(request.POST, request.FILES, instance=category)
        if form.is_valid():
            form.save()
            return redirect('add_category')
    else:
        form = CategoryForm(instance=category)

    return render(request, 'product_category_edit.html', {'form': form})

def delete_category(request, id):
    category = get_object_or_404(category_table,product_category_id=id)
    category.delete()
    return redirect('add_category')

from django.shortcuts import render, redirect, get_object_or_404

# def start_date(request, id):
#     login_id = request.session.get('userid')
#     if not login_id:
#         return redirect('signin')

#     product = get_object_or_404(product_table, product_id=id)

#     if request.method == 'POST':
#         form = DateForm(request.POST)
#         if form.is_valid():
#             date = form.cleaned_data['date']
#             time = form.cleaned_data['time']

#             # ‚úÖ UPDATE ALL rows with same product_id
#             auction_table.objects.filter(product_id=product).update(
#                 date=date,
#                 time=time
#             )

#             return redirect('productscreator')  # change if needed
#     else:
#         form = DateForm()

#     return render(request, 'start_date_time_auction.html', {
#         'form': form,
#         'product': product
#     })

def regular_product(request):
    products = product_table.objects.filter(auction_category='fixed')
    return render(request, 'regular_shopping.html', {'products': products})
def add_to_cart(request, id):
    if request.method == 'POST':

        product = get_object_or_404(product_table, product_id=id)

        quantity = int(request.POST.get('quantity'))
        total = product.amount * quantity

        customer = get_object_or_404(
            customer_table,
            login_id=request.session.get('userid')
        )

        cart_table.objects.create(
            product_id=product,
            customer_id=customer,
            quantity=quantity,
            total_amount=total,
            purchase_status='notpaid',
            delivery_status='waiting'
        )

        return redirect('view_cart')

    return redirect('regularshopping')

def view_cart(request):
    customer = get_object_or_404(
        customer_table,
        login_id=request.session.get('userid')
    )

    cart_items = cart_table.objects.filter(
        customer_id=customer,
        purchase_status='notpaid'
    )

    grand_total = sum(item.total_amount for item in cart_items)

    return render(request, 'cart.html', {
        'cart_items': cart_items,
        'grand_total': grand_total
    })
def remove_cart(request, id):
    cart_item = get_object_or_404(cart_table, id=id)
    cart_item.delete()
    return redirect('view_cart')

def remove_cart(request, id):
    cart_item = get_object_or_404(cart_table, id=id)
    cart_item.delete()
    return redirect('view_cart')
def payment(request):

    customer = get_object_or_404(
        customer_table,
        login_id=request.session.get('userid')
    )

    cart_items = cart_table.objects.filter(
        customer_id=customer,
        purchase_status='notpaid'
    )

    grand_total = sum(item.total_amount for item in cart_items)

    if request.method == 'POST':
        form = PaymentForm(request.POST)

        if form.is_valid():
            payment = form.save(commit=False)
            payment.customer_id = customer
            payment.amount = grand_total
            payment.status = 'success'
            payment.save()

            # üî• link cart items to this payment
            cart_items.update(
                purchase_status='paid',
                payment=payment
            )

            request.session['last_payment_id'] = payment.id
            return redirect('payment_success')

    else:
        form = PaymentForm()

    return render(request, 'paymentportal.html', {
        'cart_items': cart_items,
        'grand_total': grand_total,
        'form': form
    })


def clean(self):
    cleaned_data = super().clean()
    mode = cleaned_data.get('mode')

    if mode == 'card':
        if not cleaned_data.get('name_on_card'):
                self.add_error('name_on_card', 'Required for card payment')
        if not cleaned_data.get('card_number'):
                self.add_error('card_number', 'Required for card payment')
        if not cleaned_data.get('expiry_date'):
                self.add_error('expiry_date', 'Required for card payment')
        if not cleaned_data.get('cvv'):
                self.add_error('cvv', 'Required for card payment')

        elif mode == 'upi':
            if not cleaned_data.get('upi_id'):
                self.add_error('upi_id', 'UPI ID is required')

        return cleaned_data

def payment_success(request):

    customer = get_object_or_404(
        customer_table,
        login_id=request.session.get('userid')
    )

    payment_id = request.session.get('last_payment_id')

    payment = get_object_or_404(
        payment_table,
        id=payment_id,
        customer_id=customer
    )

    cart_items = cart_table.objects.filter(payment=payment)

    grand_total = sum(item.total_amount for item in cart_items)

    return render(request, 'payment_success.html', {
        'cart_items': cart_items,
        'grand_total': grand_total,
        'payment': payment
    })
def order_history(request):

    customer = get_object_or_404(
        customer_table,
        login_id=request.session.get('userid')
    )

    payments = payment_table.objects.filter(
        customer_id=customer,
        status='success'
    ).order_by('-payment_date')

    return render(request, 'order_history.html', {
        'payments': payments
    })


def view_bill(request, id):
    customer = get_object_or_404(customer_table, login_id=request.session.get('userid'))
    payment = get_object_or_404(payment_table, payment_id=id, customer_id=customer)
    cart_items = cart_table.objects.filter(payment=payment)

    return render(request, 'payment_success.html', {
        'payment': payment,
        'cart_items': cart_items,
        'grand_total': payment.amount
    })

def product_bill(request, cart_id):

    customer = get_object_or_404(
        customer_table,
        login_id=request.session.get('userid')
    )

    cart_item = get_object_or_404(
        cart_table,
        id=cart_id,
        customer_id=customer,
        purchase_status='paid'
    )

    payment = payment_table.objects.filter(
        customer_id=customer,
        payment_date__date=cart_item.date.date(),
        status='success'
    ).last()

    return render(request, 'product_bill.html', {
        'item': cart_item,
        'payment': payment
    })

from django.shortcuts import redirect

def logout_view(request):
    request.session.flush()   # clears session securely
    return redirect('signin') # your login page

from django.utils import timezone
from datetime import datetime, timedelta
from django.db.models import Max
from django.utils import timezone
from datetime import datetime, timedelta
from django.shortcuts import get_object_or_404, render, redirect
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.db.models import Max
from datetime import datetime, timedelta

def bidding_page(request, auction_id):

    # Fetch auction & product
    auction = get_object_or_404(auction_table, auction_id=auction_id)
    product = auction.product_id

    # Logged-in customer
    customer = get_object_or_404(
        customer_table,
        login_id=request.session.get('userid')
    )

    now = timezone.now()

    # Combine date + time and make timezone-aware
    start_dt = timezone.make_aware(
        datetime.combine(
            product.auction_start_date,
            product.auction_start_time
        )
    )

    end_dt = timezone.make_aware(
        datetime.combine(
            product.auction_end_date,
            product.auction_end_time
        )
    )

    # ‚è≥ AUCTION NOT STARTED
    if now < start_dt:
        return render(request, 'auction_not_started.html', {
            'product': product,
            'start_dt': start_dt
        })

    # ‚ùå AUCTION ENDED - PERMANENTLY
    if now >= end_dt:
        highest_bid = bid_table.objects.filter(
            auction_id=auction
        ).order_by('-amount').first()

        return render(request, 'auction_ended.html', {
            'product': product,
            'winner': highest_bid
        })

    # üî• LIVE AUCTION
    highest_bid = bid_table.objects.filter(
        auction_id=auction
    ).aggregate(Max('amount'))['amount__max']

    current_price = highest_bid if highest_bid else product.amount
    error = None

    # Place bid
    if request.method == 'POST':
        bid_amount = int(request.POST.get('bid_amount'))

        if bid_amount <= current_price:
            error = "Bid must be higher than current bid"
        else:
            bid_table.objects.create(
                product_id=product,
                auction_id=auction,
                login_id=customer,
                amount=bid_amount
            )
            return redirect('add_bid', auction_id=auction.auction_id)

    bids = bid_table.objects.filter(
        auction_id=auction
    ).order_by('-amount')

    remaining_seconds = max(0, int((end_dt - now).total_seconds()))

    return render(request, 'newbidding.html', {
        'product': product,
        'current_price': current_price,
        'bids': bids,
        'remaining_seconds': remaining_seconds,
        'error': error
    })


def check_auction_status(request, auction_id):
    """AJAX endpoint to check if auction has ended"""
    from django.http import JsonResponse
    
    auction = get_object_or_404(auction_table, auction_id=auction_id)
    product = auction.product_id
    
    now = timezone.now()
    
    end_dt = timezone.make_aware(
        datetime.combine(
            product.auction_end_date,
            product.auction_end_time
        )
    )
    
    # Check if auction has ended
    auction_ended = now >= end_dt
    
    if auction_ended:
        # Get the winner (highest bidder)
        highest_bid = bid_table.objects.filter(
            auction_id=auction
        ).order_by('-amount').first()
        
        return JsonResponse({
            'ended': True,
            'winner': highest_bid.login_id.customer_name if highest_bid else None,
            'winning_amount': highest_bid.amount if highest_bid else None
        })
    
    return JsonResponse({
        'ended': False,
        'remaining_seconds': max(0, int((end_dt - now).total_seconds()))
    })
¶ *cascade08¶©*cascade08©é@ *cascade08é@ﬁB*cascade08ﬁBÒC *cascade08ÒCúD*cascade08úDßD *cascade08ßDµD*cascade08µD∂D *cascade08∂D∫D*cascade08∫DªD *cascade08ªD¡D*cascade08¡D¬D *cascade08¬D≈D*cascade08≈D∆D *cascade08∆DÓD*cascade08ÓDÔD *cascade08ÔDÒD*cascade08ÒDÛD *cascade08ÛDıD*cascade08ıDˆD *cascade08ˆD˘D*cascade08˘DáE *cascade08áEîE*cascade08îEΩE *cascade08ΩE¸E*cascade08¸EÕG *cascade08ÕG¯H*cascade08¯HˇH *cascade08ˇHÄI*cascade08ÄIûI *cascade08ûIÌI*cascade08ÌI©J *cascade08©J™J*cascade08™J´J *cascade08´J¥J*cascade08¥JµJ *cascade08µJ∂J*cascade08∂J∏J *cascade08∏JπJ*cascade08πJ∫J *cascade08∫JÌJ*cascade08ÌJÚJ *cascade08ÚJ˚J*cascade08˚J˝J *cascade08˝JãK*cascade08ãKåK *cascade08åKêK*cascade08êKëK *cascade08ëKöK*cascade08öKõK *cascade08õK†K*cascade08†K°K *cascade08°K§K*cascade08§K•K *cascade08•KßK*cascade08ßK®K *cascade08®KªK*cascade08ªKºK *cascade08ºK›K*cascade08›KﬁK *cascade08ﬁKÍK*cascade08ÍKÎK *cascade08ÎKÛK*cascade08ÛKˆK *cascade08ˆK˚K*cascade08˚K¸K *cascade08¸KˇK*cascade08ˇKûL *cascade08ûLµM*cascade08µM£N *cascade08£NßN*cascade08ßNªN *cascade08ªNøN*cascade08øN„N *cascade08„NO*cascade08OÇP *cascade08ÇPìQ*cascade08ìQºQ *cascade08ºQƒQ*cascade08ƒQ≈Q *cascade08≈Q“Q*cascade08“Q”Q *cascade08”QÈQ*cascade08ÈQÍQ *cascade08ÍQQ*cascade08QÒQ *cascade08ÒQ¸Q*cascade08¸Q˝Q *cascade08˝QïR*cascade08ïRñR *cascade08ñR¶R*cascade08¶R€R *cascade08€RŒU*cascade08ŒUœU *cascade08œU—U*cascade08—U“U *cascade08“UﬁU*cascade08ﬁUﬂU *cascade08ﬂU‰U*cascade08‰UÂU *cascade08ÂUúV*cascade08úV¶V *cascade08¶V®V*cascade08®V∞V *cascade08∞VŸV*cascade08ŸV‹V *cascade08‹V‡V*cascade08‡V·V *cascade08·VËV*cascade08ËVÈV *cascade08ÈVÓV*cascade08ÓVÔV *cascade08ÔVéW*cascade08éWèW *cascade08èWòW*cascade08òWôW *cascade08ôWüW*cascade08üW†W *cascade08†W∞W*cascade08∞W±W *cascade08±W“W*cascade08“W”W *cascade08”W‰W*cascade08‰WÁW *cascade08ÁW•Y*cascade08•Y®Y *cascade08®Y–Z*cascade08–Z°[ *cascade08°[Ô[*cascade08Ô[π\ *cascade08π\é]*cascade08é]ö] *cascade08ö]˝]*cascade08˝]à` *cascade08à`±`*cascade08±`∑„ *cascade082Bfile:///c:/AuctionProject/myenv/Scripts/myproject/auction/views.py