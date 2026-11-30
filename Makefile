.PHONY: up down migrate makemigrations createsuperuser seed test lint shell logs purge

up:
	docker compose up -d --build

down:
	docker compose down

migrate:
	docker compose exec web python manage.py migrate

makemigrations:
	docker compose exec web python manage.py makemigrations

createsuperuser:
	docker compose exec web python manage.py createsuperuser

seed:
	docker compose exec web python manage.py seed_demo

test:
	docker compose exec web pytest

lint:
	docker compose exec web ruff check .

purge:
	docker compose exec web python manage.py purge_expired

shell:
	docker compose exec web python manage.py shell

logs:
	docker compose logs -f web
