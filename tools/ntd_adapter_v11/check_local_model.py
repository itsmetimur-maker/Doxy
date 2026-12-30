"""Check presence of explicitly selected Ollama model using loopback only."""
import sys
import vision_review
if __name__=="__main__":
    try:
        if len(sys.argv)!=2:raise ValueError("Supply exact local model name")
        print("Local model digest:",vision_review.local_model(sys.argv[1]))
    except Exception as e:
        print("Model unavailable:",e);raise SystemExit(1)
