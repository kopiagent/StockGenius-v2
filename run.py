"""
StockGenius v2 - Entry Point
Run with: python run.py
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8798, reload=False, log_level="info")
