from decimal import Decimal
from uuid import uuid4

import pytest

from app.core.errors import ProductNotFoundError
from app.db.models import Category
from app.repositories.category_repository import CategoryRepository
from app.repositories.product_repository import ProductRepository
from app.schemas.product import ProductCreate
from app.services.product_service import ProductService

from app.repositories.product_repository import ProductRepository
from app.repositories.category_repository import CategoryRepository


@pytest.fixture
def repo(mocker):
    return mocker.create_autospec(ProductRepository, instance=True)

@pytest.fixture
def categories(mocker):
    return mocker.create_autospec(CategoryRepository, instance=True)

@pytest.fixture
def service(repo, categories):
    return ProductService(repo, categories)


async def test_get_by_id_unknown_raises_not_found(service, repo):
    repo.get_by_id.return_value = None
    with pytest.raises(ProductNotFoundError):
        await service.get_by_id(uuid4())


async def test_create_with_a_category_asks_the_category_helper(service, repo, categories):
    beauty = Category(id=uuid4(), name="Beauty")
    categories.get_by_name.return_value = beauty
    data = ProductCreate(title="Laptop", price=Decimal("1000.00"), stock=10, category="Beauty")

    result = await service.create(data)

    categories.get_or_create.assert_awaited_once_with("Beauty")
    saved_product = repo.add.await_args.args[0]
    assert saved_product.title == "Laptop"
    assert saved_product.price == Decimal("1000.00")
    assert saved_product.stock == 10
    assert saved_product.category is beauty
    assert result["category"] == "beauty"