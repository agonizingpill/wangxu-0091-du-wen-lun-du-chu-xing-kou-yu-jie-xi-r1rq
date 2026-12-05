"""Assemble ferry network, dock dictionary, and travel question API slices."""

from fastapi import APIRouter

from domain import alias_routes, network, recommendation_routes, travel_routes

router = APIRouter()
for feature in (network.router, alias_routes.router, recommendation_routes.router,
                travel_routes.router):
    router.include_router(feature)
