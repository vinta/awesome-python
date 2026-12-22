Map DynamoDB items to Python objects with PynamoDB. For MongoDB, use MongoEngine in sync code, Beanie in async code, or Django MongoDB Backend for Django models.

How to choose:

- DynamoDB tables: PynamoDB
- A synchronous document mapper for MongoDB: MongoEngine
- Async MongoDB queries with Pydantic models: Beanie
- Django's ORM on MongoDB: Django MongoDB Backend

### PynamoDB

Use PynamoDB to [map an `Order` class to your DynamoDB table](https://pynamodb.readthedocs.io/en/latest/quickstart.html#creating-a-model). If the partition key is `customer_id` and the sort key is `order_id`, [`Order.query(42)`](https://pynamodb.readthedocs.io/en/latest/quickstart.html#querying) yields customer 42's orders.

### MongoEngine

Pick MongoEngine for synchronous MongoDB queries with [Django-like syntax](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/integrations/#orm-like-layers). Define `Order` as a [`Document` that matches your existing collection](https://mongoengine-odm.readthedocs.io/guide/defining-documents.html#working-with-existing-data). To find customer 42's orders, use [`Order.objects(customer_id=42)`](https://mongoengine-odm.readthedocs.io/guide/querying.html#filtering-queries).

### Beanie

Use Beanie for async MongoDB queries with [Pydantic models](https://beanie-odm.dev/tutorial/defining-a-document/). Loop over `Order.find(Order.customer_id == 42)` with [`async for`](https://beanie-odm.dev/tutorial/finding-documents/).

### Django MongoDB Backend

Pick Django MongoDB Backend if you want Django's own models and QuerySets. [Map your `Order` model to the existing MongoDB collection](https://www.mongodb.com/docs/languages/python/django-mongodb/current/model-data/models/#define-a-model), then [filter by customer](https://www.mongodb.com/docs/languages/python/django-mongodb/current/interact-data/specify-a-query/#retrieve-matching-documents) with `Order.objects.filter(customer_id=42)`.
