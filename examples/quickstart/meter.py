"""Read one fictional meter request from Faultbook. No network or credentials."""

import json
import sys

request = json.load(sys.stdin)
readings = {"meter": "42 MWh", "count": "4", "unit": "MWh"}
answer = readings.get(request["input_id"])
if answer is None:
    print(json.dumps({"missing": True}))
else:
    print(json.dumps({"response": answer, "evidence": ["connect", answer]}))
