#!/usr/bin/env python3
"""
AI-Trading System - Entry Point
Run this file to start the bot
"""
import sys
import os

# Add src to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.main import main

if __name__ == "__main__":
    main()
