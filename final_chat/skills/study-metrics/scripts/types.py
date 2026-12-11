import sys
ALLOWED=('auc','accuracy','sensitivity','specificity','patients','test_ecgs')
if __name__=='__main__':
    value=sys.argv[1].lower().strip() if len(sys.argv)>1 else ''
    print(value if value in ALLOWED else 'нет в базе')
