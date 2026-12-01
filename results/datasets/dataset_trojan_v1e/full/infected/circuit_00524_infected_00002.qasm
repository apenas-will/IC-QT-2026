OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
u(pi/2,0,pi) q[1];
cx q[0],q[1];
u(pi/2,0,pi) q[1];
ccx q[2],q[1],q[0];
