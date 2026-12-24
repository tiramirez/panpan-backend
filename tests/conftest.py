import os
import pytest
import boto3
from moto import mock_aws

EXAMPLE_STORE_CONFIG = os.path.join(os.path.dirname(__file__), "../config/store_config.example.json")

os.environ.setdefault("PANPAN_ENV", "test")
os.environ.setdefault("PANPAN_TABLE_NAME", "panpan-test-orders")
os.environ.setdefault("PANPAN_BUCKET_NAME", "panpan-test-content")
os.environ.setdefault("PANPAN_QUEUE_URL", "https://sqs.us-east-1.amazonaws.com/123456789012/panpan-test-orders")
os.environ.setdefault("PANPAN_GMAIL_USERNAME_PARAM", "/panpan/test/gmail-username")
os.environ.setdefault("PANPAN_GMAIL_PASSWORD_PARAM", "/panpan/test/gmail-password")
os.environ.setdefault("PANPAN_APPSCRIPT_URL_PARAM", "/panpan/test/appscript-url")
os.environ.setdefault("PANPAN_APPSCRIPT_TOKEN_PARAM", "/panpan/test/appscript-token")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")


TEST_SECRETS = {
    "/panpan/test/gmail-username": "sender@example.com",
    "/panpan/test/gmail-password": "test-password",
    "/panpan/test/appscript-url": "https://script.google.com/macros/s/test/exec",
    "/panpan/test/appscript-token": "secret-token",
}


@pytest.fixture
def aws_mock():
    from shared import settings

    with mock_aws():
        # Created by hand in real environments (see README "Secrets")
        ssm = boto3.client("ssm", region_name="us-east-1")
        for name, value in TEST_SECRETS.items():
            ssm.put_parameter(Name=name, Value=value, Type="SecureString")
        settings.clear_secret_cache()
        yield
        settings.clear_secret_cache()


@pytest.fixture
def dynamodb_table(aws_mock):
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    table = dynamodb.create_table(
        TableName="panpan-test-orders",
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    return table


@pytest.fixture
def s3_bucket(aws_mock):
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="panpan-test-content")
    return s3


@pytest.fixture
def sqs_queue(aws_mock):
    sqs = boto3.client("sqs", region_name="us-east-1")
    response = sqs.create_queue(QueueName="panpan-test-orders")
    os.environ["PANPAN_QUEUE_URL"] = response["QueueUrl"]
    return sqs


@pytest.fixture
def store_config(s3_bucket):
    """store_config.json is uploaded manually in real environments; tests use the committed example."""
    with open(EXAMPLE_STORE_CONFIG, "rb") as f:
        s3_bucket.put_object(Bucket="panpan-test-content", Key="store_config.json", Body=f.read())
