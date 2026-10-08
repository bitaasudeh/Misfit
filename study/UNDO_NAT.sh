iptables -t nat -D POSTROUTING -s 172.30.0.0/16 ! -d 172.30.0.0/16 -j MASQUERADE
