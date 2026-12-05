from .bloom import BloomFilter

USERS = [f"user:{n}" for n in range(10_000)]


def test_every_added_key_is_reported_present():
    bloom = BloomFilter(USERS)
    assert all(user in bloom for user in USERS)


def test_ten_bits_per_key_give_about_one_percent_false_positives():
    bloom = BloomFilter(USERS)
    false_positives = sum(f"visitor:{n}" in bloom for n in range(10_000))
    assert false_positives < 200
