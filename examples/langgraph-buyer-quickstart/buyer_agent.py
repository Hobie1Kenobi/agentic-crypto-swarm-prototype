# buyer_agent.py

def check_offer(offer):
    # Mock implementation to check offer
    if offer['price'] > 100:
        return False
    return True

def decide_purchase(offer):
    # Mock implementation to decide purchase
    if check_offer(offer):
        print(f'Purchasing {offer}')
    else:
        print(f'Refusing {offer}')

if __name__ == '__main__':
    mock_offers = [{'name': 'Item1', 'price': 50}, {'name': 'Item2', 'price': 150}]
    for offer in mock_offers:
        decide_purchase(offer)