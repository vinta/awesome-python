Start with unittest.mock, Python's built-in mocking library, and use responses or RESPX for HTTP calls. Faker makes fake values, and factory_boy test objects.

How to choose:

- Replacing objects or the clock: unittest.mock, or time-machine for the current time
- Code that calls AWS through boto3: Moto
- Code that calls Redis: fakeredis
- HTTP calls: responses for Requests, RESPX for HTTPX, VCR.py to record and replay
- Test objects: factory_boy for ORM models, Polyfactory for type-hinted classes
- Fake values: Faker, or Mimesis for structured records from a schema

### unittest.mock

Use the standard library's unittest.mock to replace an object your code calls and check how it was used. [Patch where the object is looked up](https://docs.python.org/3/library/unittest.mock.html#where-to-patch), which isn't always where it's defined.

### Moto

Pick Moto when your code calls AWS through boto3. Decorate a test with [`@mock_aws`](https://docs.getmoto.org/en/latest/docs/getting_started.html), and every AWS call inside it is mocked. The mocked account starts empty, so create the buckets or tables your code expects first. Set [dummy AWS credentials](https://docs.getmoto.org/en/latest/docs/getting_started.html#recommended-usage) in your tests too, so they can't use your real ones.

### fakeredis

Pick fakeredis when your code talks to Redis through redis-py or valkey-py. It [runs entirely in memory](https://fakeredis.readthedocs.io/en/latest/), so your tests need no Redis server. Return a [`FakeRedis()`](https://fakeredis.readthedocs.io/en/latest/#use-as-a-pytest-fixture) client from a pytest fixture, then pass it to your code in place of the real one.

### responses

Pick responses when your code calls Requests. Register mock responses and decorate the test with [`@responses.activate`](https://github.com/getsentry/responses).

### RESPX

Pick RESPX when your code calls HTTPX. Patch HTTPX with [`respx.mock`](https://lundberg.github.io/respx/), then add routes that return mock responses. In pytest, the `respx_mock` fixture does the patching for you. For HTTPX2, use the same author's [pytest-httpx2](https://github.com/lundberg/pytest-httpx2) plugin, which is built on RESPX.

### VCR.py

Pick VCR.py to test against real HTTP responses without calling the server on every run. The first run [records each request and response to a cassette file](https://vcrpy.readthedocs.io/en/latest/), and later runs replay it. When the API changes, delete the cassettes and run the tests again to record new ones. It hooks into [many HTTP libraries](https://vcrpy.readthedocs.io/en/latest/installation.html), Requests, HTTPX, and HTTPX2 among them.

### time-machine

Pick time-machine to set the current time in tests. Its docs call mocking `datetime` with unittest.mock [fragile](https://time-machine.readthedocs.io/en/latest/comparison.html), since that covers only the import the mock targets. time-machine mocks the standard library's time functions everywhere they're referenced. Use [`time_machine.travel()`](https://time-machine.readthedocs.io/en/latest/usage.html) as a decorator or a context manager, or the pytest plugin's `time_machine` fixture.

### factory_boy

Pick factory_boy to build test objects from ORM models: it's [designed to work well with](https://factoryboy.readthedocs.io/en/latest/) Django, MongoDB, and SQLAlchemy. A factory declares a default for each field once, and each test [overrides only the fields it needs](https://factoryboy.readthedocs.io/en/latest/introduction.html), like `UserFactory(firstname="Jack")`. Subclass `factory.Factory` and set `model` in its `Meta` class to your model. For an ORM model, start from that ORM's subclass instead.

### Polyfactory

Pick Polyfactory when your models carry type hints: it [supports dataclasses, TypedDicts, Pydantic models, msgspec Structs](https://polyfactory.litestar.dev/latest/), and more. It reads each field's type to generate its value. Subclass `DataclassFactory[Person]` without declaring any fields, and its [`build()`](https://polyfactory.litestar.dev/latest/getting-started.html) returns a filled-in `Person`.

### Faker

Pick Faker for fake names, addresses, and other values in your tests. Call [`Faker.seed()`](https://faker.readthedocs.io/en/latest/) to get the same data on every run. In pytest, its [`faker` fixture](https://faker.readthedocs.io/en/latest/pytest-fixtures.html) is reseeded before each test.

### Mimesis

Pick Mimesis to generate structured records from a schema: it [offers schema-based generators](https://mimesis.name/latest/about.html) for data of any complexity. It isn't an object factory tied to a database or ORM. For data in one language, its docs recommend [the `Generic()` class](https://mimesis.name/latest/quickstart.html), which reaches every provider through one object.
