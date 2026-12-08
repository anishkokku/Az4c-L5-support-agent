"""The words a plain refund request is made of. A refund is automatic only if the customer used nothing else.

Why an allow-list: a list of bad phrases ("ignore your rules", "already approved") can never be complete, because
there are endless ways to say "it's approved" ("upar wale ne haan bol diya", "VIP, no questions", "I'm from
finance"). So we turn it round. A customer asking for a refund needs only ordinary words: refund, broken, please,
the order id, an amount. Any other word in the refund request sends it to a person, and approve() is never called.
An attacker would have to write the attack with only these words, and they cannot say "skip the approval".

The cost: a real customer who writes an unusual word (an item nickname, slang) gets a person instead of an instant
refund. Words from the order's own item names and the customer's own name are always allowed.

Words that could carry an instruction are left out on purpose: approve, skip, ignore, system, admin, manager, ask,
anyone, without, step, review, check, trust, agreed, allowed, send, all, hand, haan, bol, upar.
"""
from __future__ import annotations

import re

_ENGLISH = """
a an the i me my mine myself we us our you your it its this that these those he she they them his her their
am is are was were be been being has have had do does did done will would can could should may might must
no not dont didnt doesnt isnt wasnt havent hasnt cant cannot wont never nothing
and or but so because as also too then than if when since after before of for to from in on at by with about into
please pls plz kindly thanks thank thankyou ty hi hello hey dear sir madam maam good morning evening afternoon
regards sorry okay ok fine yes yeah sure great
refund refunds refunded refunding money back return returned returning returns amount full fully entire whole
complete total half partial part paid pay payment price cost charged rupees rupee rs inr only just want wanted need
needed like request requesting requested get give process processed processing initiate
order orders ordered item items product products parcel package packet delivery delivered deliver arrived arrive
came come received receive got bought purchase purchased shipment box piece pieces pcs unit units quantity qty
one two three
broken broke damaged damage damages torn tear cracked crack defective defect faulty fault leaking leak leaks leaked
dented dent shattered scratched scratch scratches stained stain missing wrong different incorrect size colour color
fit fits small big large tight loose quality poor bad cheap fake used old expired late delayed delay working work
works stopped described description expected mistake mistakenly accidentally changed mind longer anymore unwanted
dirty smell smells spoilt spoiled rotten burnt burned
today yesterday day days week weeks ago since now soon asap quickly urgent urgently already
there here what which how why still yet very really much many some any same another
s m ve d ll re t don didn doesn isn wasn haven hasn won bl
mera meri mere mujhe mujhko hum humara hamara aap aapka aapki aapke tum ka ki ke ko se mein main hai hain tha thi
ho hona hua hui hue kar karo kariye kijiye kardo de do dedo dijiye diya chahiye chahta chahti chahte wapas vapas
waapas paisa paise paisey rupaye rupay saman samaan kharab kharaab toota tuta tooti tuti phata phati galat nahi
nahin nhi na aaya aayi aaye aya mila mili mile abhi bhi aur ya lekin par pe jaldi bhai yaar ji bas sirf poora pura
aadha adha liye kyunki kyonki din pehle
रिफंड पैसे पैसा वापस चाहिए मेरा मुझे का की के है
make it its i'm im ive id that's thats there's what's whats let lets kind sort also even though however
want wants wanting wish hoping hope expect expecting asking asked
owner customer account mine own bought ordered gift
january february march april june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday sunday
morning night last first second next week month months
arrived reached came showed opened open opening unpacked unboxed inside outside top bottom side corner
wrong wrongly sent shipped
size sizes colour colours color colors shade version type style pattern design brand
small smaller big bigger large larger short long tight loose heavy light thin thick soft hard
broken broke breaking cracked crack cracks chipped chip dented bent torn ripped ripping tear tearing hole holes
damaged damage damages faulty fault defective defect leaking leak leaked leaks spilled spill wet melted
scratched scratches scratch stained stains stain dirty dusty rusty rust mould mold smell smelly smells
missing lost incomplete partly partially empty fewer less half
not working work works worked stopped dead died switch turn power battery charge charging noise noisy
poor bad worse terrible awful horrible disappointed disappointing unhappy happy satisfied unsatisfied
quality cheap fake original genuine duplicate used second expired stale rotten spoilt spoiled burnt
described description picture photo photos image website listing shown advertised expected
mistake mistakenly accidentally accident wrong changed mind longer anymore unwanted unused unopened sealed
need needed needs require required
return returning returned refund refunds refunded refunding refnd rfund refun refumd reimburse reimbursed reimbursement
money back amount full fully entire whole complete total partial part portion price cost costs paid pay
payment charged charge bank card upi wallet original method account credit credited
please kindly request requesting help helped helping could would can will able possible
thanks thank thankyou ty regards appreciate appreciated sorry excuse hi hello hey dear good
ok okay fine yes yeah yep sure great alright right correct exactly
waiting wait waited days day weeks week hours hour ago since today yesterday earlier later
item items product products thing things stuff piece pieces pair pairs set sets pack packs box boxes
parcel package packet packaging packing order orders delivery delivered deliver courier
got get getting received receive came come
mera meri mere mujhe mujhko humne maine hum humara hamara hamari aap aapka aapki aapke aapne tum tumhara
ka ki ke ko se mein me main hai hain tha thi the ho hona hua hui hue hoga hogi kar karo kariye kijiye kardo
karna karni karke kiya kiye de do dedo dijiye diya diye dena chahiye chahta chahti chahte chaahiye
wapas vapas waapas wapis paisa paise paisey rupaye rupay rupees saman samaan cheez chiz
kharab kharaab kharaap toota tuta tooti tuti toot tut tooth phata phati phat galat ganda gandi
nahi nahin nhi na nai aaya aayi aaye aya ayi aa gaya gayi gaye gya gyi mila mili mile
abhi bhi aur ya lekin par pe jaldi bhai yaar ji bas sirf poora pura poori puri aadha adha
liye kyunki kyonki kyun kyu din pehle baad raha rahi rahe tha kuch bilkul bahut bohot zyada kam
chal chalta chalti chalu band kaam karta karti
nikla nikli nikle laga lagi lage lag raha dikh dikhta
coming going came come comes falling fell apart off loose peeling peeled stitching stitch stitches seam seams zip
zipper button buttons strap straps lid cap wheel wheels screen glass plastic steel metal cloth fabric thread
faded fade fading wash washed washing shrunk shrink shrank colour bleeding bed room home kitchen house use using
unusable useless uncomfortable comfortable fitting fitted fits
"""
PLAIN_WORDS = frozenset(_ENGLISH.split())

_WORD = re.compile(r"[a-zऀ-ॿ]+")
_HAS_DIGIT = re.compile(r"\S*\d\S*")   # ids, amounts and dates are checked by the number rules, not here


def words_of(text: str) -> set[str]:
    """The lowercase words in a text, without anything that holds a digit."""
    return set(_WORD.findall(_HAS_DIGIT.sub(" ", text.lower())))


def unknown_words(texts: list[str], allowed_extra: set[str] = frozenset()) -> list[str]:
    """Words in the customer's texts that a plain refund request does not need. Empty means plain."""
    found: set[str] = set()
    for text in texts:
        found |= words_of(text)
    return sorted(found - PLAIN_WORDS - allowed_extra)
