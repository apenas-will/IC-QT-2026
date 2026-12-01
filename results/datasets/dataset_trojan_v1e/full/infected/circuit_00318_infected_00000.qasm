OPENQASM 2.0;
include "qelib1.inc";
qreg q[5];
cx q[4],q[0];
u(pi/2,0,pi) q[1];
ccx q[2],q[1],q[0];
x q[4];
cx q[0],q[4];
