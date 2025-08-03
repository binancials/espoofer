#!/usr/bin/env python3
"""
Test script to debug channel variable issues with ARI
"""
import asyncio
import os
from aiohttp import ClientSession, BasicAuth
from urllib.parse import quote

# Configuration
ARI_HOST = os.environ.get("ARI_HOST", "localhost")
ARI_PORT = os.environ.get("ARI_PORT", "8088")
ARI_APP = os.environ.get("STASIS_APP", "xmlflow")
ARI_USER = os.environ.get("ARI_USER", "xmlflow_app")
ARI_PASS = os.environ.get("ARI_PASS", "Chebby1234")
ARI_BASE = f"http://{ARI_HOST}:{ARI_PORT}/ari"

auth = BasicAuth(ARI_USER, ARI_PASS)

async def test_variable_setting():
    """Test different ways to set and retrieve variables"""
    
    async with ClientSession(auth=auth) as session:
        print("=== Testing Variable Setting Methods ===\n")
        
        # Method 1: Create channel with variables in originate
        print("1. Testing originate with variables parameter...")
        flow_url = "http://localhost:8000/flows/test.xml"
        encoded_flow_url = quote(flow_url, safe="")
        variables_str = f"flow_url={encoded_flow_url},test_var=test_value"
        
        params = {
            "endpoint": "SIP/sigmatel/226613043144276",
            "app": ARI_APP,
            "callerId": "TestVars 1234",
            "variables": variables_str,
        }
        
        print(f"Variables string: {variables_str}")
        
        async with session.post(f"{ARI_BASE}/channels", params=params) as resp:
            if resp.status < 300:
                channel_data = await resp.json(content_type=None)
                channel_id = channel_data.get("id")
                print(f"Created channel: {channel_id}")
                
                # Wait a moment for channel to initialize
                await asyncio.sleep(2)
                
                # Test various ways to get variables
                await test_get_variables(session, channel_id)
                
                # Test setting variables after creation
                await test_set_variables(session, channel_id)
                
                # Clean up
                async with session.post(f"{ARI_BASE}/channels/{channel_id}/hangup") as hangup_resp:
                    print(f"Hangup response: {hangup_resp.status}")
            else:
                text = await resp.text()
                print(f"Failed to create channel: {resp.status} - {text}")

async def test_get_variables(session, channel_id):
    """Test different ways to get variables"""
    print(f"\n--- Testing variable retrieval for {channel_id} ---")
    
    # Method 1: Get channel info
    print("Getting channel info...")
    async with session.get(f"{ARI_BASE}/channels/{channel_id}") as resp:
        if resp.status < 300:
            channel_info = await resp.json(content_type=None)
            variables = channel_info.get("variables", {})
            print(f"Variables from channel info: {variables}")
            print(f"Full channel keys: {list(channel_info.keys())}")
        else:
            text = await resp.text()
            print(f"Failed to get channel info: {resp.status} - {text}")
    
    # Method 2: Try to get specific variables
    print("\nGetting individual variables...")
    for var_name in ["flow_url", "test_var", "CUSTOM_VAR_NAME"]:
        async with session.get(f"{ARI_BASE}/channels/{channel_id}/variable", params={"variable": var_name}) as resp:
            if resp.status < 300:
                try:
                    var_data = await resp.json(content_type=None)
                    print(f"Variable {var_name}: {var_data}")
                except:
                    text = await resp.text()
                    print(f"Variable {var_name} (text): {text}")
            else:
                text = await resp.text()
                print(f"Variable {var_name} failed: {resp.status} - {text}")

async def test_set_variables(session, channel_id):
    """Test setting variables after channel creation"""
    print(f"\n--- Testing variable setting for {channel_id} ---")
    
    # Set some test variables
    test_vars = {
        "flow_url": "http://localhost:8000/flows/test-set.xml",
        "custom_var": "custom_value_set",
        "another_var": "another_value_set"
    }
    
    for var_name, var_value in test_vars.items():
        print(f"Setting {var_name}={var_value}")
        async with session.post(f"{ARI_BASE}/channels/{channel_id}/variable", 
                               params={"variable": var_name, "value": var_value}) as resp:
            if resp.status < 300:
                print(f"Successfully set {var_name}")
            else:
                text = await resp.text()
                print(f"Failed to set {var_name}: {resp.status} - {text}")
    
    print("\nRetrieving set variables...")
    await test_get_variables(session, channel_id)

async def test_ari_config():
    """Test ARI configuration"""
    print("\n=== Testing ARI Configuration ===")
    
    async with ClientSession(auth=auth) as session:
        # Get ARI info
        async with session.get(f"{ARI_BASE}/asterisk/info") as resp:
            if resp.status < 300:
                info = await resp.json(content_type=None)
                print(f"Asterisk info: {info}")
            else:
                print(f"Could not get Asterisk info: {resp.status}")

if __name__ == "__main__":
    print("Testing Asterisk ARI Variable Handling")
    print("=" * 50)
    
    asyncio.run(test_ari_config())
    asyncio.run(test_variable_setting())