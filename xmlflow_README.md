# XMLFlow ARI Application

This is an Asterisk REST Interface (ARI) application that executes XML-based call flows using the Stasis application framework.

## Problem Fixed

The original issue was that channel variables were not being retrieved from Asterisk when creating channels via the ARI `/channels` endpoint. This was happening because:

1. **Channel variables might not be immediately available** in the StasisStart event
2. **ARI configuration** may require specific settings to include variables in channel JSON
3. **Timing issues** where variables aren't populated until after the channel is fully initialized

## Solutions Implemented

### 1. Multi-attempt Variable Retrieval
The app now tries multiple approaches to get channel variables:
- Check StasisStart event for variables
- Fetch from channel info API
- Request individual variables by name
- Check StasisStart args for variable data
- Look for alternative variable fields

### 2. Retry Logic
Added retry logic with delays to handle timing issues where variables aren't immediately available.

### 3. Enhanced Logging
Added comprehensive logging to debug variable retrieval issues.

### 4. Configuration Awareness
The app now handles cases where ARI is not configured to include channel variables in events.

## ARI Configuration Requirements

To ensure channel variables are included in ARI responses, add this to your `ari.conf`:

```ini
[general]
enabled = yes
channelvars = flow_url,CUSTOM_VAR_NAME,ANOTHER_VAR
```

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Copy `.env.example` to `.env` and configure:
```bash
cp .env.example .env
# Edit .env with your Asterisk settings
```

3. Run the application:
```bash
python3 app.py
```

## Testing

### Using the debug script:
```bash
python3 debug_channel.py
```

### Using curl (your original command):
```bash
curl -v -u xmlflow_app:Chebby1234 -X POST \
  "http://localhost:8088/ari/channels?endpoint=SIP/sigmatel/226613043144276&app=xmlflow&callerId=AcmeSupport%2018005551234&variables=CUSTOM_VAR_NAME=custom_value,ANOTHER_VAR=another_value,flow_url=$(python3 -c 'import urllib.parse; print(urllib.parse.quote(\"http://localhost:8000/flows/86ba83c2-9bdf-4d46-85a8-be7ee3f01325.xml\", safe=\"\"))')"
```

### Using the HTTP API:
```bash
curl -X POST http://localhost:8000/start_flow \
  -H "Content-Type: application/json" \
  -d '{
    "flow": "<Flow><Play src=\"sound:hello\"/></Flow>",
    "callerid": "Test 1234",
    "to": "226613043144276",
    "provider": "sigmatel",
    "prefix": "",
    "variables": {"custom_var": "test_value"}
  }'
```

## Files Created/Modified

- `app.py` - Main application with improved variable handling
- `debug_channel.py` - Debug script for testing channel creation
- `test_curl.py` - URL encoding validation script
- `flows/welcome.xml` - Default welcome flow
- `flows/86ba83c2-9bdf-4d46-85a8-be7ee3f01325.xml` - Test flow
- `requirements.txt` - Updated with necessary dependencies
- `.env.example` - Environment configuration template

## Key Features

1. **XML Flow Engine**: Execute call flows defined in XML
2. **Audio Proxy**: Transcode remote audio URLs to Asterisk-compatible format
3. **HTTP API**: REST interface for starting flows
4. **Variable Support**: Handle channel variables for dynamic flows
5. **Error Handling**: Robust error handling and logging

## API Endpoints

- `POST /start_flow` - Start a new call with XML flow
- `GET /flows/{filename}` - Serve XML flow files
- `GET /audio_proxy?url={encoded_url}` - Proxy and transcode audio

## Environment Variables

- `ARI_HOST` - Asterisk ARI host (default: localhost)
- `ARI_PORT` - Asterisk ARI port (default: 8088) 
- `ARI_USER` - ARI username (default: xmlflow_app)
- `ARI_PASS` - ARI password (default: Chebby1234)
- `STASIS_APP` - Stasis application name (default: xmlflow)
- `FLOW_PORT` - HTTP server port (default: 8000)
- `FLOW_DIR` - Flow XML directory (default: ./flows)