import uuid

from tests.conftest import Api, admin_with_mfa, enable_mfa, leaf_image, make_user

SELLER = {"business_name": "Kisan Seeds", "phone": "+91 98765 43210", "address": "12 Market Road, Hadapsar", "state": "Maharashtra", "district": "Pune"}
PRODUCT = {"title": "Hybrid maize seed", "category": "seeds", "description": "Certified seed", "unit": "4 kg bag", "price_paise": 120000, "stock": 10}
SHIP = {"name": "Ravi", "phone": "9876500000", "address": "Survey 5, near the school, Loni", "pincode": "412201"}


def approved_seller(admin, email="seller@example.com", **kw):
    seller = make_user(email)
    s = seller.put("/api/v1/shop/seller", json={**SELLER, **kw}).json()["seller"]
    assert s["status"] == "pending"
    r = admin.post(f"/api/v1/admin/shop/sellers/{s['id']}", json={"status": "approved", "reason": "Licence checked"})
    assert r.status_code == 200, r.text
    enable_mfa(seller)  # an approved seller must have 2-step verification
    return seller, s["id"]


def listing(seller, **kw):
    r = seller.post("/api/v1/shop/seller/products", json={**PRODUCT, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def checkout(buyer, lines, key=None, **kw):
    body = {**SHIP, **kw, "items": [{"product_id": p["id"], "quantity": q, "price_paise": p["price_paise"]} for p, q in lines]}
    return buyer.post("/api/v1/shop/orders", json=body, headers={"Idempotency-Key": key or uuid.uuid4().hex})


def stock(seller, product):
    return next(p for p in seller.get("/api/v1/shop/seller/products").json()["items"] if p["id"] == product["id"])["stock"]


def move(seller, order_id, status, note=None):
    return seller.post(f"/api/v1/shop/seller/orders/{order_id}/status", json={"status": status, "note": note})


def test_only_an_approved_seller_can_list_and_buyers_see_only_those():
    admin = admin_with_mfa()
    seller = make_user("new@example.com")
    assert seller.post("/api/v1/shop/seller/products", json=PRODUCT).json()["error"]["code"] == "not_a_seller"
    s = seller.put("/api/v1/shop/seller", json=SELLER).json()["seller"]
    assert seller.post("/api/v1/shop/seller/products", json=PRODUCT).json()["error"]["code"] == "seller_not_approved"
    assert make_user("nosy@example.com").post(f"/api/v1/admin/shop/sellers/{s['id']}", json={"status": "approved", "reason": "self"}).status_code == 403
    admin.post(f"/api/v1/admin/shop/sellers/{s['id']}", json={"status": "approved", "reason": "Checked"})
    # an approved seller still needs 2-step verification for the seller tools
    assert seller.post("/api/v1/shop/seller/products", json=PRODUCT).json()["error"]["code"] == "mfa_setup_required"
    enable_mfa(seller)
    p = listing(seller)
    buyer = make_user("buyer@example.com")
    assert [x["id"] for x in buyer.get("/api/v1/shop/products").json()["items"]] == [p["id"]]
    admin.post(f"/api/v1/admin/shop/sellers/{s['id']}", json={"status": "suspended", "reason": "Complaints"})
    assert buyer.get("/api/v1/shop/products").json()["items"] == [] and buyer.get(f"/api/v1/shop/products/{p['id']}").status_code == 404
    assert checkout(buyer, [(p, 1)]).json()["error"]["code"] == "unavailable"
    # a suspended seller cannot lift the suspension by editing the details
    assert seller.put("/api/v1/shop/seller", json={**SELLER, "business_name": "New name"}).json()["seller"]["status"] == "suspended"


def test_changing_seller_details_needs_a_new_check():
    seller, _ = approved_seller(admin_with_mfa())
    assert seller.put("/api/v1/shop/seller", json=SELLER).json()["seller"]["status"] == "approved"
    assert seller.put("/api/v1/shop/seller", json={**SELLER, "address": "A different godown, Pune"}).json()["seller"]["status"] == "pending"


def test_pesticides_cannot_be_listed():
    seller, _ = approved_seller(admin_with_mfa())
    for bad in ({"title": "Imidacloprid 17.8 SL"}, {"title": "Super spray", "description": "A strong insecticide"}, {"title": "Glyphosate"},
                {"title": "Weed killer 1L"}):
        r = seller.post("/api/v1/shop/seller/products", json={**PRODUCT, **bad})
        assert r.json()["error"]["code"] == "pesticide_not_allowed", bad
    p = listing(seller, title="Neem cake", category="organic")
    assert seller.put(f"/api/v1/shop/seller/products/{p['id']}", json={**PRODUCT, "title": "Mancozeb"}).status_code == 400
    assert seller.post("/api/v1/shop/seller/products", json={**PRODUCT, "category": "chemicals"}).json()["error"]["code"] == "unknown_category"
    assert seller.post("/api/v1/shop/seller/products", json={**PRODUCT, "price_paise": 0}).status_code == 422


def test_search_filters_and_sorting():
    admin = admin_with_mfa()
    seller, _ = approved_seller(admin)
    other, _ = approved_seller(admin, "seller2@example.com", business_name="Drip House", district="Nashik")
    a = listing(seller)
    b = listing(other, title="Drip pipe", category="irrigation", price_paise=50000)
    buyer = make_user("search@example.com")
    ids = lambda **q: [x["id"] for x in buyer.get("/api/v1/shop/products", params=q).json()["items"]]
    assert ids(q="drip") == [b["id"]] and ids(category="seeds") == [a["id"]] and ids(district="nashik") == [b["id"]]
    assert ids(sort="price_low") == [b["id"], a["id"]] and ids(sort="price_high") == [a["id"], b["id"]]
    assert ids(q="%") == [b["id"], a["id"]] and ids(q="zzz") == []


def test_full_order_lifecycle_with_stock_notifications_and_review():
    admin = admin_with_mfa()
    seller, _ = approved_seller(admin)
    p = listing(seller)
    buyer = make_user("full@example.com")
    r = checkout(buyer, [(p, 3)])
    assert r.status_code == 201, r.text
    o = r.json()["orders"][0]
    assert o["total_paise"] == 360000 and o["payment"] == "cash_on_delivery" and o["status"] == "placed" and stock(seller, p) == 7
    assert o["seller"]["phone"] == SELLER["phone"]
    mine = seller.get("/api/v1/shop/seller/orders").json()["items"][0]
    assert mine["delivery"]["address"] == SHIP["address"]
    assert any(n["category"] == "order" and n["title"] == "New order" for n in seller.get("/api/v1/notifications").json()["items"])
    assert buyer.post(f"/api/v1/shop/orders/{o['id']}/review", json={"product_id": p["id"], "rating": 5}).json()["error"]["code"] == "not_delivered"
    assert move(seller, o["id"], "delivered").json()["error"]["code"] == "invalid_transition"
    for status in ("accepted", "shipped"):
        assert move(seller, o["id"], status).json()["status"] == status
    assert buyer.post(f"/api/v1/shop/orders/{o['id']}/cancel").json()["error"]["code"] == "cannot_cancel"
    assert move(seller, o["id"], "delivered").json()["status"] == "delivered"
    assert move(seller, o["id"], "cancelled", "too late").status_code == 409 and stock(seller, p) == 7
    assert any(n["title"] == "Your order is delivered" for n in buyer.get("/api/v1/notifications").json()["items"])
    review = {"product_id": p["id"], "rating": 4, "comment": "Good germination"}
    assert buyer.post(f"/api/v1/shop/orders/{o['id']}/review", json=review).status_code == 201
    assert buyer.post(f"/api/v1/shop/orders/{o['id']}/review", json=review).json()["error"]["code"] == "already_reviewed"
    d = buyer.get(f"/api/v1/shop/products/{p['id']}").json()
    assert d["rating"] == 4 and d["reviews"] == 1 and d["review_list"][0]["comment"] == "Good germination"


def test_stock_returns_on_cancel_and_reject():
    seller, _ = approved_seller(admin_with_mfa())
    p = listing(seller)
    buyer = make_user("cancel@example.com")
    o = checkout(buyer, [(p, 4)]).json()["orders"][0]
    assert buyer.post(f"/api/v1/shop/orders/{o['id']}/cancel").json()["status"] == "cancelled" and stock(seller, p) == 10
    assert buyer.post(f"/api/v1/shop/orders/{o['id']}/cancel").status_code == 409 and stock(seller, p) == 10   # never returned twice
    o = checkout(buyer, [(p, 2)]).json()["orders"][0]
    assert move(seller, o["id"], "rejected").json()["error"]["code"] == "reason_required"
    assert move(seller, o["id"], "rejected", "Out of this variety").json()["status"] == "rejected" and stock(seller, p) == 10


def test_cannot_oversell_and_a_failed_cart_changes_nothing():
    admin = admin_with_mfa()
    seller, _ = approved_seller(admin)
    other, _ = approved_seller(admin, "seller3@example.com", business_name="Second Shop")
    a, b = listing(seller), listing(other, title="Sickle", category="tools", stock=1)
    buyer = make_user("over@example.com")
    r = checkout(buyer, [(a, 2), (b, 2)])
    assert r.json()["error"]["code"] == "out_of_stock" and r.json()["error"]["details"]["stock"] == 1
    assert stock(seller, a) == 10 and stock(other, b) == 1 and buyer.get("/api/v1/shop/orders").json()["items"] == []
    assert checkout(buyer, [(b, 1)]).status_code == 201
    assert checkout(make_user("late@example.com"), [(b, 1)]).json()["error"]["code"] == "out_of_stock"


def test_cart_with_two_sellers_makes_two_orders_and_repeat_requests_make_none():
    admin = admin_with_mfa()
    seller, _ = approved_seller(admin)
    other, _ = approved_seller(admin, "seller4@example.com", business_name="Second Shop")
    a, b = listing(seller), listing(other, title="Hand hoe", category="tools", price_paise=30000)
    buyer = make_user("two@example.com")
    key = uuid.uuid4().hex
    first = checkout(buyer, [(a, 1), (b, 2)], key=key).json()["orders"]
    again = checkout(buyer, [(a, 1), (b, 2)], key=key).json()["orders"]
    assert sorted(o["total_paise"] for o in first) == [60000, 120000]
    assert sorted(o["id"] for o in again) == sorted(o["id"] for o in first)
    assert len(buyer.get("/api/v1/shop/orders").json()["items"]) == 2 and stock(seller, a) == 9 and stock(other, b) == 8
    assert buyer.post("/api/v1/shop/orders", json={**SHIP, "items": []}).status_code == 422


def test_price_change_duplicate_lines_and_own_product_are_refused():
    seller, _ = approved_seller(admin_with_mfa())
    p = listing(seller)
    buyer = make_user("price@example.com")
    seller.put(f"/api/v1/shop/seller/products/{p['id']}", json={**PRODUCT, "price_paise": 130000})
    r = checkout(buyer, [(p, 1)])
    assert r.json()["error"]["code"] == "price_changed" and r.json()["error"]["details"]["price_paise"] == 130000
    now = {**p, "price_paise": 130000}
    assert checkout(buyer, [(now, 1), (now, 2)]).json()["error"]["code"] == "duplicate_line"
    assert checkout(seller, [(now, 1)]).json()["error"]["code"] == "own_product"
    assert checkout(buyer, [(now, 1)], phone="abc").status_code == 422
    unverified = make_user("unverified@example.com", verify=False)
    assert checkout(unverified, [(now, 1)]).json()["error"]["code"] == "verification_required"
    assert stock(seller, p) == 10


def test_orders_are_private():
    admin = admin_with_mfa()
    seller, _ = approved_seller(admin)
    stranger, _ = approved_seller(admin, "seller5@example.com", business_name="Stranger Shop")
    p = listing(seller)
    buyer, nosy = make_user("mine@example.com"), make_user("nosy2@example.com")
    o = checkout(buyer, [(p, 1)]).json()["orders"][0]
    assert nosy.get("/api/v1/shop/orders").json()["items"] == []
    assert nosy.post(f"/api/v1/shop/orders/{o['id']}/cancel").status_code == 404
    assert stranger.get("/api/v1/shop/seller/orders").json()["items"] == []
    assert move(stranger, o["id"], "accepted").status_code == 404
    assert stranger.put(f"/api/v1/shop/seller/products/{p['id']}", json=PRODUCT).status_code == 404
    assert Api().get("/api/v1/shop/products").status_code == 401


def test_report_and_admin_removal():
    admin = admin_with_mfa()
    seller, _ = approved_seller(admin)
    p = listing(seller)
    buyer = make_user("report@example.com")
    assert buyer.post(f"/api/v1/shop/products/{p['id']}/report", json={"comment": "Fake brand"}).status_code == 201
    assert admin.get("/api/v1/admin/shop").json()["reports"][0]["comment"] == "Fake brand"
    assert admin.post(f"/api/v1/admin/shop/products/{p['id']}/remove", json={"reason": "Counterfeit"}).status_code == 200
    assert buyer.get("/api/v1/shop/products").json()["items"] == [] and admin.get("/api/v1/admin/shop").json()["reports"] == []
    assert seller.put(f"/api/v1/shop/seller/products/{p['id']}", json=PRODUCT).json()["error"]["code"] == "listing_removed"


def test_product_photo_upload_is_checked_and_served():
    seller, _ = approved_seller(admin_with_mfa())
    p = listing(seller)
    url = f"/api/v1/shop/seller/products/{p['id']}/photo"
    bad = seller.post(url, files={"file": ("x.jpg", b"not an image" * 20, "image/jpeg")})
    assert bad.json()["error"]["code"] == "invalid_image"
    ok = seller.post(url, files={"file": ("seed.jpg", leaf_image(), "image/jpeg")})
    assert ok.status_code == 200 and ok.json()["photo_url"]
    r = make_user("sees@example.com").get(ok.json()["photo_url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_shop_data_is_in_the_export():
    from app.core import database
    from app.models import User
    from app.modules.account import build_export
    seller, _ = approved_seller(admin_with_mfa())
    p = listing(seller)
    buyer = make_user("export@example.com")
    checkout(buyer, [(p, 1)])
    db = database.SessionLocal()
    data = build_export(db, db.query(User).filter(User.email == "export@example.com").one())
    db.close()
    assert data["shop_orders"][0]["ship_address"] == SHIP["address"] and data["seller_profile"] == []
