from flask import Flask, request, jsonify, send_from_directory, render_template
from flask_cors import CORS
from datetime import datetime, timedelta

app = Flask(__name__)
CORS(app)

# Initialize locations and slots
locations = ["Orion Mall", "Phoenix Marketcity", "Mantri Square", "Garuda Mall", "Forum Mall"]
slots = {loc: {f"{r}{c}": "vacant" for r in "ABCDEFGHIJ" for c in range(1, 11)} for loc in locations}

# Data storage
users = {}
bookings = {}
history = {}
pending_payments = {}
swap_offers = {}  # phone -> {slot, location, expires_at}

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/static/<path:filename>')
def static_files(filename):
    return send_from_directory('static', filename)

@app.route('/api/login', methods=['POST'])
def login():
    phone = request.json.get("phone")
    if not phone:
        return jsonify(success=False, message="Phone required"), 400
    users[phone] = True
    history.setdefault(phone, [])

    if phone in bookings:
        booking = bookings[phone]
        return jsonify(success=True, booking={
            "slot": booking["slot"],
            "start_time": booking["start_time"].isoformat(),
            "vehicle": booking["vehicle"],
            "location": booking["location"]
        })

    return jsonify(success=True)

@app.route('/api/slots', methods=['GET'])
def get_slots():
    location = request.args.get("location")
    if location not in slots:
        return jsonify(success=False, message="Invalid location"), 400
    return jsonify(slots[location])

@app.route('/api/book', methods=['POST'])
def book():
    data = request.json
    phone = data.get("phone")
    slot = data.get("slot")
    vehicle = data.get("vehicle")
    location = data.get("location")

    if not all([phone, slot, vehicle, location]):
        return jsonify(success=False, message="Missing data"), 400
    if slots[location][slot] == "occupied":
        return jsonify(success=False, message="Slot occupied"), 400

    slots[location][slot] = "occupied"
    bookings[phone] = {
        "slot": slot,
        "start_time": datetime.now(),
        "vehicle": vehicle,
        "location": location
    }
    return jsonify(success=True)

@app.route('/api/end', methods=['POST'])
def end():
    phone = request.json.get("phone")
    booking = bookings.pop(phone, None)
    if not booking:
        return jsonify(success=False, message="No active booking"), 400

    end_time = datetime.now()
    duration = end_time - booking["start_time"]
    minutes = int(duration.total_seconds() / 60)
    amount = max(minutes, 1) * 5

    pending_payments[phone] = {
        "slot": booking["slot"],
        "duration": f"{minutes} min",
        "fee": amount,
        "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
        "location": booking["location"]
    }

    return jsonify(success=True, summary={
        "slot": booking["slot"],
        "duration": f"{minutes} min",
        "fee": amount
    })

@app.route('/api/pay', methods=['POST'])
def pay():
    phone = request.json.get("phone")
    payment = pending_payments.pop(phone, None)
    if not payment:
        return jsonify(success=False, message="No pending payment")

    slot = payment["slot"]
    location = payment["location"]
    slots[location][slot] = "vacant"

    history[phone].append({
        "slot": slot,
        "duration": payment["duration"],
        "fee": f"₹{payment['fee']}",
        "date": payment["end_time"],
        "location": location
    })
    return jsonify(success=True)

@app.route('/api/history', methods=['GET'])
def get_history():
    phone = request.args.get("phone")
    return jsonify(history.get(phone, []))

# ==============================
# Swap My Spot API Endpoints
# ==============================

@app.route('/api/swap-intent', methods=['POST'])
def swap_intent():
    phone = request.json.get("phone")
    if phone not in bookings:
        return jsonify(success=False, message="No active booking to announce"), 400

    booking = bookings[phone]
    swap_offers[phone] = {
        "slot": booking["slot"],
        "location": booking["location"],
        "expires_at": datetime.now() + timedelta(minutes=2)
    }
    return jsonify(success=True)


@app.route('/api/swap-available', methods=['GET'])
def swap_available():
    now = datetime.now()
    valid_offers = []
    expired = []

    for phone, offer in list(swap_offers.items()):
        if offer["expires_at"] > now:
            valid_offers.append({**offer, "phone": phone})
        else:
            expired.append(phone)
            # Auto-end the booking
            if phone in bookings:
                booking = bookings.pop(phone)
                end_time = now
                duration = end_time - booking["start_time"]
                minutes = int(duration.total_seconds() / 60)
                amount = max(minutes, 1) * 5

                pending_payments[phone] = {
                    "slot": booking["slot"],
                    "duration": f"{minutes} min",
                    "fee": amount,
                    "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "location": booking["location"]
                }

                slots[booking["location"]][booking["slot"]] = "vacant"
                history.setdefault(phone, []).append({
                    "slot": booking["slot"],
                    "duration": f"{minutes} min",
                    "fee": f"₹{amount}",
                    "date": end_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "location": booking["location"]
                })

            del swap_offers[phone]

    return jsonify(valid_offers)



@app.route('/api/swap-confirm', methods=['POST'])
def swap_confirm():
    data = request.json
    requester = data.get("requester")  # The user accepting the swap
    target = data.get("target")        # The user who offered their slot

    if target not in bookings:
        return jsonify(success=False, message="Swap offer no longer valid"), 400
    if target not in swap_offers:
        return jsonify(success=False, message="Swap offer has expired"), 400
    if requester in bookings:
        return jsonify(success=False, message="You already have an active booking"), 400

    # End target's booking and move to history
    booking = bookings.pop(target)
    end_time = datetime.now()
    duration = end_time - booking["start_time"]
    minutes = int(duration.total_seconds() / 60)
    amount = max(minutes, 1) * 5

    history.setdefault(target, [])
    history[target].append({
        "slot": booking["slot"],
        "duration": f"{minutes} min",
        "fee": f"₹{amount}",
        "date": end_time.strftime("%Y-%m-%d %H:%M:%S"),
        "location": booking["location"]
    })

    # Assign the same slot to the requester
    bookings[requester] = {
        "slot": booking["slot"],
        "start_time": datetime.now(),
        "vehicle": "N/A (swapped)",
        "location": booking["location"]
    }

    swap_offers.pop(target, None)
    return jsonify(success=True)

if __name__ == "__main__":
    app.run(debug=True)

