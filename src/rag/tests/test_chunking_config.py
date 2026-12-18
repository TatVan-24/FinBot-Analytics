
import pytest

from rag.chunking.config import ChunkingConfig


def test_default_config():
    config = ChunkingConfig()

    assert config.max_tokens == 512
    assert config.overlap_tokens == 100
    assert config.strategy == "structure_aware"
    assert config.encoding_name == "cl100k_base"


def test_custom_config():
    config = ChunkingConfig(
        max_tokens=1024,
        overlap_tokens=150,
    )

    assert config.max_tokens == 1024
    assert config.overlap_tokens == 150


@pytest.mark.parametrize("value", [0, -1, 1.5, True])
def test_invalid_max_tokens(value):
    with pytest.raises(ValueError):
        ChunkingConfig(max_tokens=value)


@pytest.mark.parametrize("value", [-1, 1.5, True])
def test_invalid_overlap_tokens(value):
    with pytest.raises(ValueError):
        ChunkingConfig(overlap_tokens=value)


def test_overlap_must_be_smaller_than_max_tokens():
    with pytest.raises(ValueError):
        ChunkingConfig(max_tokens=100, overlap_tokens=100)


def test_unsupported_strategy():
    with pytest.raises(ValueError):
        ChunkingConfig(strategy="fixed_size")


def test_empty_encoding_name():
    with pytest.raises(ValueError):
        ChunkingConfig(encoding_name=" ")
