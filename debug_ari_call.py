#!/usr/bin/env python3
"""
Debug script to test the exact ARI channel creation with variables
"""
import asyncio
import os
from aiohttp import ClientSession, BasicAuth
from urllib.parse import quote, unquote

# Configuration
ARI_HOST = os.environ.get("ARI_HOST", "localhost")
ARI_PORT = os.environ.get("ARI_PORT", "8088")
ARI_APP = os.environ.get("STASIS_APP", "xmlflow")
ARI_USER = os.environ.get("ARI_USER", "xmlflow_app")
ARI_PASS = os.environ.get("ARI_PASS", "Chebby1234")
ARI_BASE = f"http://{ARI_HOST}:{ARI_PORT}/ari"

auth = BasicAuth(ARI_USER, ARI_PASS)

async def test_exact_curl_command():
    """Test the exact curl command format"""
    
    # Build the exact variables string as in the curl command
    flow_url = "http://localhost:8000/flows/86ba83c2-9bdf-4d46-85a8-be7ee3f01325.xml"
    encoded_flow_url = quote(flow_url, safe="")
    variables_str = f"CUSTOM_VAR_NAME=custom_value,ANOTHER_VAR=another_value,flow_url={encoded_flow_url}"
    
    print(f"Testing exact curl command with variables: {variables_str}")
    
    async with ClientSession(auth=auth) as session:
        # Test 1: Exact curl parameters
        params = {
            "endpoint": "SIP/sigmatel/226613043144276",
            "app": ARI_APP,
            "callerId": "AcmeSupport 18005551234",
            "variables": variables_str,
        }
        
        print(f"Creating channel with params: {params}")
        print(f"Full URL would be: {ARI_BASE}/channels?{chr(38).join([f'{k}={v}' for k, v in params.items()])}")
        
        async with session.post(f"{ARI_BASE}/channels", params=params) as resp:
            print(f"Channel creation response: {resp.status}")
            response_text = await resp.text()
            print(f"Response body: {response_text}")
            
            if resp.status >= 300:
                print(f"Failed to create channel: {resp.status}")
                return None
            
            try:
                channel_data = await resp.json(content_type=None)
                channel_id = channel_data.get("id")
                print(f"Created channel: {channel_id}")
                return channel_id
            except:
                print(f"Could not parse JSON response: {response_text}")
                return None

async def test_variable_formats():
    """Test different variable formats to see which one works"""
    
    flow_url = "http://localhost:8000/flows/86ba83c2-9bdf-4d46-85a8-be7ee3f01325.xml"
    encoded_flow_url = quote(flow_url, safe="")
    
    # Test different variable formats
    test_formats = [
        # Format 1: Standard format
        f"CUSTOM_VAR_NAME=custom_value,ANOTHER_VAR=another_value,flow_url={encoded_flow_url}",
        
        # Format 2: Try without encoding
        f"CUSTOM_VAR_NAME=custom_value,ANOTHER_VAR=another_value,flow_url={flow_url}",
        
        # Format 3: Try with different separators
        f"CUSTOM_VAR_NAME=custom_value;ANOTHER_VAR=another_value;flow_url={encoded_flow_url}",
        
        # Format 4: Try as individual parameters (won't work but let's see)
        "flow_url=" + encoded_flow_url,
    ]
    
    async with ClientSession(auth=auth) as session:
        for i, variables_str in enumerate(test_formats, 1):
            print(f"\n--- Test Format {i} ---")
            print(f"Variables: {variables_str}")
            
            params = {
                "endpoint": "SIP/sigmatel/226613043144276",
                "app": ARI_APP,
                "callerId": f"Test{i} 1234",
                "variables": variables_str,
            }
            
            async with session.post(f"{ARI_BASE}/channels", params=params) as resp:
                print(f"Response: {resp.status}")
                if resp.status < 300:
                    try:
                        channel_data = await resp.json(content_type=None)
                        channel_id = channel_data.get("id")
                        print(f"Created channel: {channel_id}")
                        
                        # Wait a moment then hang up
                        await asyncio.sleep(1)
                        async with session.post(f"{ARI_BASE}/channels/{channel_id}/hangup") as hangup_resp:
                            print(f"Hangup response: {hangup_resp.status}")
                    except Exception as e:
                        print(f"Error: {e}")
                else:
                    text = await resp.text()
                    print(f"Failed: {text}")

if __name__ == "__main__":
    print("Testing exact curl command format...")
    channel_id = asyncio.run(test_exact_curl_command())
    
    if channel_id:
        print(f"\nChannel {channel_id} was created successfully")
        print("Now testing different variable formats...")
        asyncio.run(test_variable_formats())
    else:
        print("Channel creation failed, skipping format tests")