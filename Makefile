.PHONY: up down migrate makemigrations createsuperuser seed test shell logs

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

shell:
	docker compose exec web python manage.py shell

logs:
	docker compose logs -f web
