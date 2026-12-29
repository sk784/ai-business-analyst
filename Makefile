.PHONY: test demo eval-retrieval run up down
test:
	cd backend && python -m unittest discover -s tests -v
demo:
	cd backend && python -m tests.demo_public
eval-retrieval:
	cd backend && python -m tests.eval_retrieval
run:
	cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
up:
	docker compose up --build -d
down:
	docker compose down
