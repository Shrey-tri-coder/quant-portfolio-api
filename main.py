import datetime
import pandas as pd
import yfinance as yf
from fastapi import FastAPI, Depends, BackgroundTasks
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from apscheduler.schedulers.background import BackgroundScheduler
from contextlib import asynccontextmanager

# ==========================================
# 1. DATABASE SETUP (Infrastructure)
# ==========================================
# Using SQLite for local testing. Maps to a local file called quant_data.db
SQLALCHEMY_DATABASE_URL = "sqlite:///./quant_data.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ==========================================
# 2. DATABASE MODELS (Schema)
# ==========================================
class PortfolioWeight(Base):
    __tablename__ = "portfolio_weights"
    
    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime, default=datetime.datetime.utcnow)
    ticker = Column(String, index=True)
    weight = Column(Float)
    signal = Column(String) # e.g., BUY, SELL, HOLD

# Generate the tables in the database immediately upon running
Base.metadata.create_all(bind=engine)

# ==========================================
# 3. ETL PIPELINE LOGIC (Math & Data Science)
# ==========================================
def calculate_inverse_vol_weights(tickers):
    """Fetches live data, calculates 30-day volatility, and returns inverse-vol weights."""
    data = yf.download(tickers, period="3mo")['Adj Close']
    returns = data.pct_change().dropna()
    
    # Calculate rolling volatility (standard deviation of returns)
    volatility = returns.rolling(window=30).std().iloc[-1]
    
    # Inverse volatility weighting: lower risk gets higher allocation
    inv_vol = 1.0 / volatility
    weights = inv_vol / inv_vol.sum()
    return weights.to_dict()

def run_etl_job():
    """Extracts data, runs the transformation, and loads it into the SQL database."""
    print("Starting automated ETL pipeline...")
    tickers = ["BTC-USD", "ETH-USD", "GLD"]
    
    try:
        latest_weights = calculate_inverse_vol_weights(tickers)
    except Exception as e:
        print(f"ETL Failed during calculation: {e}")
        return

    db = SessionLocal()
    try:
        for ticker, weight in latest_weights.items():
            # Basic threshold logic for signals
            signal = "BUY" if weight > 0.35 else "HOLD"
            
            new_entry = PortfolioWeight(
                ticker=ticker, 
                weight=float(weight), 
                signal=signal
            )
            db.add(new_entry)
        
        db.commit()
        print("ETL job completed successfully. Database updated.")
    except Exception as e:
        db.rollback()
        print(f"Database insertion failed: {e}")
    finally:
        db.close()

# ==========================================
# 4. FASTAPI APPLICATION (Server & Deployment)
# ==========================================
# Set up the background task scheduler
scheduler = BackgroundScheduler()
scheduler.add_job(run_etl_job, 'cron', hour=0, minute=1) # Runs automatically at 12:01 AM

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(title="Quant Portfolio API", lifespan=lifespan)

@app.get("/")
def health_check():
    return {"status": "System Online", "message": "FastAPI Quant Engine is running."}

@app.get("/api/v1/weights")
def get_latest_weights(db: Session = Depends(get_db)):
    """Returns the most recent portfolio allocations from the database."""
    records = db.query(PortfolioWeight).order_by(PortfolioWeight.id.desc()).limit(3).all()
    return {"latest_allocations": records}

@app.post("/api/v1/trigger-etl")
def trigger_etl_manually(background_tasks: BackgroundTasks):
    """Allows a user to manually run the ETL pipeline asynchronously."""
    background_tasks.add_task(run_etl_job)
    return {"status": "Processing", "message": "ETL job triggered in the background."}
