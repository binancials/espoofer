# Fix for Channel Variables Not Appearing

## The Problem
Channel variables passed during ARI channel origination are not appearing in StasisStart events or being retrievable via the variable API.

## Root Cause
Asterisk ARI requires explicit configuration to include channel variables in JSON responses.

## Solution 1: Configure Asterisk ARI (Recommended)

Edit `/etc/asterisk/ari.conf` and add:

```ini
[general]
enabled = yes
channelvars = flow_url,CUSTOM_VAR_NAME,ANOTHER_VAR
```

Then restart Asterisk:
```bash
sudo systemctl restart asterisk
# OR
sudo asterisk -rx "core restart now"
```

## Solution 2: Set Variables After Channel Creation

If you can't modify Asterisk configuration, use this workaround in your app:

```python
async def set_channel_variables(session, channel_id, variables_dict):
    """Set variables on a channel after creation"""
    for var_name, var_value in variables_dict.items():
        try:
            await rest_post(session, f"/channels/{channel_id}/variable", 
                          params={"variable": var_name, "value": var_value})
            log.info(f"Set variable {var_name}={var_value} on channel {channel_id}")
        except Exception as e:
            log.error(f"Failed to set variable {var_name}: {e}")
```

## Solution 3: Modified app.py Approach

Update your `handle_new_channel` function to parse variables from the origination request if they're not in the event:

```python
async def handle_new_channel(session, stasis_event):
    channel = stasis_event.get("channel", {})
    channel_id = channel.get("id")
    
    # Check if this channel was created by our app
    # If so, we can look up the variables from our recent origination calls
    variables = {}
    
    # Try to get variables from multiple sources
    # ... existing code ...
    
    # If still no variables, set them manually if we know what they should be
    if not variables:
        # Parse from channel name or caller ID if they contain encoded info
        caller_name = channel.get("caller", {}).get("name", "")
        if "flow_url=" in caller_name:
            # Extract encoded variables from caller name
            # This is a hack but works if you encode them there
            pass
```

## Testing

Run the test script to verify variable handling:

```bash
python3 test_variables.py
```

## Debugging Steps

1. Check if ARI is configured to include variables:
   ```bash
   asterisk -rx "core show settings" | grep channelvars
   ```

2. Test variable setting manually:
   ```bash
   curl -u xmlflow_app:Chebby1234 -X POST \
     "http://localhost:8088/ari/channels/CHANNEL_ID/variable?variable=test&value=123"
   ```

3. Test variable retrieval:
   ```bash
   curl -u xmlflow_app:Chebby1234 \
     "http://localhost:8088/ari/channels/CHANNEL_ID/variable?variable=test"
   ```

## Current Issue Analysis

Based on your logs, the variables are not being set during origination. This means either:

1. The `variables` parameter in your curl command is not being processed correctly
2. Asterisk ARI configuration doesn't include the variables in responses
3. There's a timing issue where variables aren't immediately available

The 404 "Provided variable was not found" errors confirm that the variables are never being set on the channel in the first place.

## Recommended Action

1. **First**: Add the `channelvars` configuration to `ari.conf`
2. **Second**: Run the test script to verify it works
3. **Third**: If still failing, implement the post-creation variable setting workaround