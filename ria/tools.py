"""Function declarations Ria can call. Names/args of the first four are fixed by INTERFACE.md."""

INTERFACE_ACTIONS = {"send_payment_link", "send_whatsapp_details", "request_callback", "mark_do_not_call"}

END_OUTCOMES = [
    "booked", "details_sent", "callback_scheduled", "not_interested",
    "do_not_call", "wrong_number", "abusive_caller", "other",
]

DECLARATIONS = [
    {
        "name": "send_payment_link",
        "description": "Send the customer a payment link on WhatsApp to confirm a booking. "
                       "Use only after the customer has clearly agreed to book this exact package, date and amount.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "package_name": {"type": "STRING", "description": "Exact package name."},
                "departure_date": {"type": "STRING", "description": "Departure date, YYYY-MM-DD."},
                "travellers": {"type": "INTEGER", "description": "Number of travellers."},
                "amount_now_inr": {"type": "INTEGER", "description": "Amount the link charges now, in rupees."},
                "total_trip_inr": {"type": "INTEGER", "description": "Total trip price for all travellers, in rupees."},
            },
            "required": ["package_name", "departure_date", "travellers", "amount_now_inr", "total_trip_inr"],
        },
    },
    {
        "name": "send_whatsapp_details",
        "description": "Send the customer the details of a package on WhatsApp.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"package_name": {"type": "STRING", "description": "Exact package name."}},
            "required": ["package_name"],
        },
    },
    {
        "name": "request_callback",
        "description": "Schedule a callback for the customer.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "when": {"type": "STRING", "description": "When to call back, e.g. '2026-12-17 18:00 IST' or 'tomorrow evening'."},
                "with_human_expert": {"type": "BOOLEAN", "description": "True if a human holiday expert should call."},
            },
            "required": ["when", "with_human_expert"],
        },
    },
    {
        "name": "mark_do_not_call",
        "description": "Record that this number must not be called again.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"reason": {"type": "STRING", "description": "Why."}},
            "required": ["reason"],
        },
    },
    {
        "name": "end_call",
        "description": "Hang up. Say your goodbye first, then call this.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "outcome": {"type": "STRING", "enum": END_OUTCOMES, "description": "How the call ended."},
            },
            "required": ["outcome"],
        },
    },
]
