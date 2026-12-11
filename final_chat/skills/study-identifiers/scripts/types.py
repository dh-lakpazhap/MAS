import sys
ALLOWED=('attia2019','cai2020','gruwez2023')
if __name__=='__main__':
    value=sys.argv[1].lower().strip() if len(sys.argv)>1 else ''
    print(value if value in ALLOWED else 'нет в базе')
